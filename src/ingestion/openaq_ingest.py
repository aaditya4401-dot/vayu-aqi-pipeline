"""Real ground-station air quality from OpenAQ v3 (CPCB, DPCC and IMD monitors).

Each of the 7 Vayu locations is matched to the nearest *currently reporting*
government monitor. OpenAQ keeps legacy sensor ids on the same station that stopped
reporting in 2018, so sensors are chosen by their latest timestamp, not by name.
Hourly averages are pulled from ``/sensors/{id}/hours``. Concentrations are
converted to ug/m3 where a sensor reports ppb. All timestamps are UTC.
"""

import asyncio
import logging
import math
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from dotenv import load_dotenv

from src.ingestion.validators import (
    DELHI_LOCATIONS,
    AQIReading,
    StationMeasurement,
    _pm25_to_indian_aqi,
)
from src.storage.sources import PRIMARY_AQI_SOURCE

load_dotenv()
logger = logging.getLogger(__name__)

BASE_URL = "https://api.openaq.org/v3"
MAX_RETRIES = 3
BACKOFF_BASE = 2
CALL_SPACING_S = 1.1          # OpenAQ free tier allows 60 requests per minute
MAX_STATION_KM = 5.0          # a location is only matched to a monitor this close
FRESH_WINDOW = timedelta(hours=48)
PAGE_LIMIT = 1000

# Parameter -> (our field, ppb->ug/m3 factor at 25 C, 1 atm; None when already ug/m3)
PARAMS: dict[str, str] = {"pm25": "pm25", "pm10": "pm10", "no2": "no2", "so2": "so2", "o3": "o3", "co": "co"}
PPB_TO_UGM3: dict[str, float] = {"no2": 1.88, "so2": 2.62, "o3": 1.96, "co": 1.145}

StationMap = dict[str, dict[str, Any]]


def _headers() -> dict[str, str]:
    key = os.getenv("OPENAQ_API_KEY", "")
    return {"X-API-Key": key} if key else {}


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres."""
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


def _parse_utc(text: str | None) -> datetime | None:
    """Parse an OpenAQ ISO timestamp into a naive UTC datetime."""
    if not text:
        return None
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)


async def _get(client: httpx.AsyncClient, path: str, params: dict[str, Any], description: str) -> dict[str, Any]:
    """GET with 3 retries and exponential backoff; honours the rate-limit reset on HTTP 429."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = await client.get(f"{BASE_URL}{path}", params=params, timeout=30)
            if resp.status_code == 429:
                wait = float(resp.headers.get("X-Ratelimit-Reset", BACKOFF_BASE ** attempt)) + 1
                logger.warning("OpenAQ rate limited (%s), sleeping %.0fs", description, wait)
                await asyncio.sleep(wait)
                continue
            resp.raise_for_status()
            await asyncio.sleep(CALL_SPACING_S)
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            if attempt == MAX_RETRIES:
                logger.error("OpenAQ failed after %d tries (%s): %s", MAX_RETRIES, description, exc)
                raise
            await asyncio.sleep(BACKOFF_BASE ** attempt)
    raise RuntimeError(f"OpenAQ rate limit not cleared ({description})")


async def discover_stations(client: httpx.AsyncClient) -> StationMap:
    """Match each Vayu location to its nearest live government monitor.

    Args:
        client: Shared httpx client carrying the OpenAQ API key header.

    Returns:
        ``{location_id: {"oaq_id", "name", "km", "sensors": {param: (sensor_id, ppb?)}}}``.
        Locations with no live monitor within ``MAX_STATION_KM`` are omitted.
    """
    now = datetime.utcnow()
    data = await _get(client, "/locations", {
        "coordinates": "28.6139,77.2090", "radius": 25000, "limit": PAGE_LIMIT, "parameters_id": 2,
    }, "OpenAQ station discovery")

    live = []
    for loc in data.get("results", []):
        last = _parse_utc((loc.get("datetimeLast") or {}).get("utc"))
        if loc.get("isMonitor") and last and now - last < FRESH_WINDOW:
            live.append(loc)

    mapping: StationMap = {}
    for loc_id, info in DELHI_LOCATIONS.items():
        ranked = sorted(
            live,
            key=lambda s: _haversine_km(info["lat"], info["lon"], s["coordinates"]["latitude"], s["coordinates"]["longitude"]),
        )
        if not ranked:
            continue
        best = ranked[0]
        km = _haversine_km(info["lat"], info["lon"], best["coordinates"]["latitude"], best["coordinates"]["longitude"])
        if km > MAX_STATION_KM:
            logger.warning("No live monitor within %.0f km of %s (nearest %.1f km)", MAX_STATION_KM, loc_id, km)
            continue
        sensors = await _live_sensors(client, best["id"], now)
        if "pm25" not in sensors:
            logger.warning("Monitor %s has no live PM2.5 sensor, skipping %s", best["name"], loc_id)
            continue
        mapping[loc_id] = {"oaq_id": best["id"], "name": best["name"], "km": round(km, 2), "sensors": sensors}
        logger.info("%s -> %s (%.1f km), params: %s", loc_id, best["name"], km, sorted(sensors))
    return mapping


async def _live_sensors(client: httpx.AsyncClient, oaq_location_id: int, now: datetime) -> dict[str, tuple[int, bool]]:
    """Pick, per pollutant, the sensor that is still reporting (newest reading wins)."""
    data = await _get(client, f"/locations/{oaq_location_id}/sensors", {}, f"sensors of {oaq_location_id}")
    chosen: dict[str, tuple[datetime, int, bool]] = {}
    for s in data.get("results", []):
        name = s["parameter"]["name"]
        last = _parse_utc((s.get("datetimeLast") or {}).get("utc"))
        if name not in PARAMS or not last or now - last > FRESH_WINDOW:
            continue
        is_ppb = s["parameter"]["units"].lower() == "ppb"
        if name not in chosen or last > chosen[name][0]:
            chosen[name] = (last, s["id"], is_ppb)
    return {name: (sid, ppb) for name, (_, sid, ppb) in chosen.items()}


async def _hourly(
    client: httpx.AsyncClient, sensor_id: int, start: datetime, end: datetime, param: str, is_ppb: bool,
) -> dict[datetime, float]:
    """Hourly mean values for one sensor, keyed by the UTC hour the average ends on."""
    out: dict[datetime, float] = {}
    page = 1
    while True:
        data = await _get(client, f"/sensors/{sensor_id}/hours", {
            "datetime_from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "datetime_to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "limit": PAGE_LIMIT, "page": page,
        }, f"hours sensor {sensor_id} p{page}")
        results = data.get("results", [])
        for row in results:
            ts = _parse_utc(row["period"]["datetimeTo"]["utc"])
            value = row.get("value")
            if ts is None or value is None or value < 0:
                continue
            out[ts.replace(minute=0, second=0, microsecond=0)] = value * PPB_TO_UGM3[param] if is_ppb else value
        if len(results) < PAGE_LIMIT:
            return out
        page += 1


async def fetch_openaq_history(days: int = 1) -> tuple[list[AQIReading], list[StationMeasurement]]:
    """Fetch hourly real-station readings for all matched locations.

    Args:
        days: How many past days of hourly data to pull (current hours included).

    Returns:
        ``(aqi_readings, station_measurements)`` both tagged with the primary source.
        Hours without both PM2.5 and PM10 are skipped. Missing gases are stored as 0.
    """
    end = datetime.utcnow()
    start = end - timedelta(days=days)
    aqi_rows: list[AQIReading] = []
    station_rows: list[StationMeasurement] = []

    async with httpx.AsyncClient(headers=_headers()) as client:
        stations = await discover_stations(client)
        for loc_id, st in stations.items():
            series: dict[str, dict[datetime, float]] = {}
            for param, (sensor_id, is_ppb) in st["sensors"].items():
                series[param] = await _hourly(client, sensor_id, start, end, param, is_ppb)
            hours = sorted(set(series.get("pm25", {})) & set(series.get("pm10", {})))
            kept = 0
            for ts in hours:
                vals = {p: series.get(p, {}).get(ts, 0.0) for p in PARAMS}
                try:
                    aqi_rows.append(AQIReading(
                        location_id=loc_id, timestamp=ts, aqi=_pm25_to_indian_aqi(vals["pm25"]),
                        pm25=min(vals["pm25"], 1500), pm10=min(vals["pm10"], 2000),
                        no2=min(vals["no2"], 1000), so2=min(vals["so2"], 1000), o3=min(vals["o3"], 1000),
                        co=min(vals["co"], 100_000), source=PRIMARY_AQI_SOURCE,
                    ))
                    station_rows.append(StationMeasurement(
                        station_id=f"openaq_{st['oaq_id']}", location_id=loc_id, timestamp=ts,
                        pm25=min(vals["pm25"], 1500), pm10=min(vals["pm10"], 2000),
                        no2=min(vals["no2"], 1000) if "no2" in series else None,
                        so2=min(vals["so2"], 1000) if "so2" in series else None,
                        o3=min(vals["o3"], 1000) if "o3" in series else None,
                        co=min(vals["co"], 100_000) if "co" in series else None,
                        source=PRIMARY_AQI_SOURCE,
                    ))
                    kept += 1
                except ValueError as exc:
                    logger.warning("Skipping invalid OpenAQ hour %s %s: %s", loc_id, ts, exc)
            logger.info("OpenAQ %s (%s): %d hourly readings", loc_id, st["name"], kept)

    return aqi_rows, station_rows


async def _test() -> None:
    """Smoke test: last 6 hours for all matched stations."""
    aqi, _ = await fetch_openaq_history(days=1)
    latest: dict[str, AQIReading] = {}
    for r in aqi:
        if r.location_id not in latest or r.timestamp > latest[r.location_id].timestamp:
            latest[r.location_id] = r
    for loc_id, r in latest.items():
        print(f"{loc_id:16s} {r.timestamp:%Y-%m-%d %H:%M} UTC  PM2.5 {r.pm25:6.1f}  PM10 {r.pm10:6.1f}  AQI {r.aqi}")


if __name__ == "__main__":
    asyncio.run(_test())
