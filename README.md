# Vayu (वायु) — Delhi Air Quality Intelligence Pipeline

> *Sanskrit for wind/air. Because the air you breathe shouldn't be a mystery.*

A data engineering and data science pipeline that ingests real government-monitor air quality (CPCB, DPCC and IMD stations via OpenAQ) and weather data for Delhi NCR, detects pollution anomalies, forecasts next-day AQI using Prophet, uncovers causal relationships between weather and pollution via Granger causality testing, and generates AI-powered health advisories — all orchestrated by Prefect and visualized in a Streamlit dashboard.

---

## Why This Exists

I spent a couple of years working in Gurugram, so Delhi NCR air quality is a problem I know from the ground. I wanted to build the data infrastructure that sits underneath AI systems, not just models on top of ready-made data.

Vayu is a complete data pipeline: ingestion from live APIs (real CPCB/DPCC/IMD monitors via OpenAQ, OpenWeather as a cross-check, Open-Meteo weather), transformation with dbt, statistical analysis including Granger causality testing, AQI forecasting, and an LLM that turns raw sensor data into health advisories. It is data engineering, data science and AI on one problem.

---

## Architecture

```
+-----------------------------------------------------------------+
|                    PREFECT ORCHESTRATION                         |
|                (Schedules & Monitors Everything)                 |
+--------+------------------+------------------+------------------+
         |                  |                  |
  +------v------+   +------v------+   +------v------+
  |   WEATHER   |   | AIR QUALITY |   | CROSS-CHECK |
  |  INGESTION  |   |  INGESTION  |   |    MODEL    |
  | OpenWeather |   |   OpenAQ    |   | OpenWeather |
  | Weather API |   | CPCB/DPCC/  |   | AirPoll API |
  |             |   | IMD stations|   | (secondary) |
  +------+------+   +------+------+   +------+------+
         |                  |                  |
         v                  v                  v
  +----------------------------------------------+
  |          VALIDATION & CLEANING                |
  |  (Pydantic v2 schemas, dedup, unit std)       |
  +---------------------+------------------------+
                        |
                        v
  +----------------------------------------------+
  |          PostgreSQL DATA WAREHOUSE            |
  |  Fact: aqi_readings, weather_readings,        |
  |        station_measurements                   |
  |  Dim: dim_stations, dim_pollutants            |
  +---------------------+------------------------+
                        |
                 +------v------+
                 |   dbt-core  |
                 |  Transform  |
                 +------+------+
                        |
         +--------------+--------------+
         v              v              v
  +------------+  +------------+  +------------+
  |  ANOMALY   |  |   AQI      |  |   DATA     |
  | DETECTION  |  |  FORECAST  |  |  QUALITY   |
  | (3 methods)|  |  (Prophet) |  |  SCORING   |
  +------+-----+  +------+-----+  +------+-----+
         |              |              |
         v              v              v
  +------+-----+  +------------+
  |  GRANGER   |  |  FEATURE   |
  | CAUSALITY  |  |   STORE    |
  | (weather   |  | (45 feats) |
  |  -> AQI)   |  |            |
  +------+-----+  +------+-----+
         |              |
         v              v
  +----------------------------------------------+
  |        LLM DIAGNOSTIC AGENT (GPT-4o-mini)     |
  |  Reads all signals -> Health advisory          |
  +---------------------+------------------------+
                        |
                        v
  +----------------------------------------------+
  |           STREAMLIT DASHBOARD                 |
  |  10 tabs: AQI overview, trends, anomalies,   |
  |  causality heatmap, features, AI advisory     |
  +----------------------------------------------+
```

### Prefect Pipeline DAG

![Prefect DAG](docs/screenshots/prefect_dag.png)

---

## Tech Stack

| Component | Tool | Why |
|-----------|------|-----|
| **Orchestration** | Prefect 2.x | Python-native, no Docker needed, local UI at localhost:4200 |
| **Data Warehouse** | PostgreSQL | Industry standard, proper star schema with SQLite fallback |
| **Transformations** | dbt-core | 10 models across staging/intermediate/marts, 54 data tests |
| **Weather Data** | OpenWeatherMap API | Free, real-time temp/humidity/wind for 7 Delhi NCR locations |
| **Air Quality Data (primary)** | OpenAQ v3: CPCB, DPCC and IMD monitors | Hourly PM2.5, PM10, NO2, SO2, O3, CO from the government monitor nearest each of the 7 locations |
| **Air Quality Model (secondary)** | OpenWeatherMap Air Pollution API | Gridded model output, kept only for cross-checking. It reads about 2x lower than the monitors |
| **Anomaly Detection** | scipy + statsmodels | Z-score, IQR, STL seasonal decomposition |
| **Causality Testing** | statsmodels | Granger causality with ADF stationarity tests |
| **Feature Engineering** | pandas | 45 features: lags, rolling stats, weather interactions, Delhi flags |
| **Forecasting** | Prophet | 24-hour AQI forecast per zone with feature store regressors |
| **AI Agent** | OpenAI GPT-4o-mini | Natural language health advisories from all pipeline signals |
| **Dashboard** | Streamlit + Plotly | 10-tab flat dark dashboard, IST display, skeleton loaders, SQLite-safe queries |
| **Data Validation** | Pydantic v2 | Schema enforcement on all data sources |

---

## Key Features

### Data Engineering
- **3 concurrent data sources** — weather, AQI, ground stations ingested in parallel via async httpx
- **Star schema warehouse** — 3 fact tables, 2 dimension tables, 5 results tables with upsert logic
- **dbt transformations** — 10 models (3 staging views, 3 intermediate views, 4 mart tables), 54 passing tests
- **Idempotent pipeline** — safe to re-run, all upserts handle duplicates gracefully

### Data Science
- **Granger Causality Testing** — 1,344 tests (24 lags x 7 weather/pollutant pairs x 7 stations + pooled) with ADF stationarity checks and differencing; see [Results and Limitations](#results-and-limitations) for what the tests do and do not show
- **Seasonal Anomaly Detection** — STL decomposition separates daily/weekly cycles so PM2.5 of 300 in November isn't flagged, but 300 in July is critical
- **45 Engineered Features** — lag (T-1 to T-24), rolling (6h/12h/24h/7d), weather interactions (wind stagnation, moisture trap, ventilation index), temporal, and 5 Delhi-specific flags (stubble season, winter inversion, Diwali week)
- **Prophet Forecasting** — 24-hour AQI forecast per zone with feature store regressors, evaluated by rolling backtest against naive baselines (see [Results and Limitations](#results-and-limitations))

### AI Layer
- **GPT-4o-mini Health Advisories** — reads anomalies, forecasts, causality insights, feature flags, and data quality scores to generate actionable health guidance by population group
- **Data Quality Transparency** — completeness, freshness, and cross-source consistency grades included in every advisory

---

## Monitoring Locations

| Station | Zone | Known For |
|---------|------|-----------|
| Anand Vihar | East Delhi | Consistently worst AQI in Delhi |
| ITO | Central Delhi | Traffic hotspot |
| RK Puram | South Delhi | Residential + traffic |
| Dwarka Sector 8 | West Delhi | Suburban reference |
| IGI Airport T3 | South-West | Open area baseline |
| Rohini | North-West Delhi | Industrial proximity |
| Noida Sector 62 | NCR | NCR expansion zone |

---

## Quick Start

### Prerequisites
- Python 3.10+
- PostgreSQL 16+ (or SQLite fallback — auto-detected)
- OpenWeatherMap API key ([free signup](https://openweathermap.org/api))
- OpenAI API key ([get one](https://platform.openai.com/api-keys))
- OpenAQ API key (required for real station data, [free](https://explore.openaq.org)); set `OPENAQ_API_KEY` in `.env`
- macOS without Homebrew: [Postgres.app](https://postgresapp.com) works well; allow your terminal under App Permissions

### Setup

```bash
# Clone and enter project
git clone <repo-url>
cd vayu-project

# Create virtual environment
python -m venv venv
source venv/bin/activate        # Linux/Mac
# venv\Scripts\activate         # Windows

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your API keys and database credentials

# Create the database (PostgreSQL)
createdb vayu                   # or via psql: CREATE DATABASE vayu;

# Initialize schema and seed dimensions
python -m src.storage.init_db

# Load 30 days of history (real monitor AQI, OpenWeather AQI, Open-Meteo weather; about 3 min because OpenAQ allows 60 requests per minute)
# Needed for forecasting, anomaly detection and causality to produce results
python -m src.orchestration.backfill --days 30

# Run the full pipeline
python -m src.orchestration.flows

# Run with Granger causality (daily)
python -m src.orchestration.flows --causality

# Launch the dashboard
python -m streamlit run src/ui/app.py
# Open http://localhost:8501

# Run the tests
python -m pytest

# Start Prefect UI (optional)
prefect server start
# Open http://localhost:4200
```

---

## Project Structure

```
vayu-project/
|-- src/
|   |-- ingestion/              # Layer 1: Data Ingestion
|   |   |-- weather_ingest.py   # OpenWeatherMap Weather API
|   |   |-- aqi_ingest.py       # OpenWeatherMap Air Pollution API
|   |   |-- openaq_ingest.py    # Real CPCB/DPCC/IMD monitors via OpenAQ (primary)
|   |   |-- station_ingest.py   # Simulated stations (demo only, off by default)
|   |   +-- validators.py       # Pydantic v2 schemas
|   |
|   |-- storage/                # Layer 2: Database
|   |   |-- db.py               # Connection manager (PG + SQLite fallback)
|   |   |-- models.py           # SQLAlchemy 2.0 ORM (11 tables)
|   |   +-- init_db.py          # Schema init, seed, upsert helpers
|   |
|   |-- analytics/              # Layer 3: Data Science
|   |   |-- anomaly_detection.py  # Z-score, IQR, STL decomposition
|   |   |-- causality.py         # Granger causality + ADF tests
|   |   |-- feature_store.py     # 45 engineered features
|   |   |-- forecasting.py       # Prophet AQI forecasting
|   |   +-- data_quality.py      # Completeness/freshness/consistency
|   |
|   |-- agent/                  # Layer 4: AI Agent
|   |   +-- advisory_agent.py   # GPT-4o-mini health advisories
|   |
|   |-- orchestration/          # Layer 5: Prefect
|   |   |-- tasks.py            # 9 @task definitions
|   |   +-- flows.py            # Pipeline DAG with concurrency
|   |
|   +-- ui/                     # Layer 6: Dashboard
|       |-- app.py              # Entry point + navigation (Dashboard, Terms, Privacy)
|       |-- dashboard.py        # Header and the 10 tabs
|       |-- data.py             # Cached, backend-agnostic SQLAlchemy loaders
|       |-- helpers.py          # IST conversion, AQI categories, season context
|       |-- theme.py            # Flat theme, skeleton loaders, components
|       +-- views/              # Tab renderers (live, analytics, ops, legal)
|
|-- dbt_project/                # dbt transformations
|   |-- models/staging/         # stg_weather, stg_aqi, stg_stations
|   |-- models/intermediate/    # hourly_zone, weather_aqi_joined, pollutants
|   +-- models/marts/           # daily_report, anomaly_log, station_comparison
|
|-- tests/                      # Test suite
|-- data/simulated/             # Simulated CPCB sensor output
|-- notebooks/                  # EDA notebooks
+-- docs/                       # Architecture docs + interview prep
```

---

## Sample AI Advisory Output

*Excerpt of a real advisory generated on 2026-11-11 from live monitor data. Real advisories vary with current data.*

```
DELHI AIR QUALITY ADVISORY - November 11, 2026

CURRENT STATUS: Delhi NCR average AQI at 190 (Moderate). The worst
affected zone is Noida Sector 62 at AQI 306 (Very Poor), PM2.5 128.0
ug/m3, against a WHO guideline of 35 ug/m3.

ANOMALY ALERT: Anand Vihar PM2.5 reached 215.0 ug/m3 (z-score 2.09).
IGI Airport T3 PM2.5 peaked at 184.0 ug/m3 (z-score 2.95).

CONTRIBUTING FACTORS: Stagnant air (wind near 0 m/s) and high humidity
across most zones, during the stubble burning season. Little north-west
wind at the time, so local sources are the likelier contributors.
```

![AI Advisory](docs/screenshots/ai_advisory.png)

---

## What Makes This Different

This isn't a standard ETL project. Three things set it apart:

1. **Granger causality testing** proves causal relationships, not just correlation — we can predict AQI deterioration hours before it happens using wind data alone.

2. **The feature store** decouples feature engineering from modeling — a production ML pattern. Adding a new feature doesn't require model code changes. 45 features across 5 categories.

3. **The AI advisory agent** synthesizes everything — anomalies, forecasts, causality insights, feature flags, and data quality scores — into actionable health guidance. It doesn't just report numbers; it explains *why* and *what to do*.

---

## Screenshots

### Dashboard Overview
![Dashboard Overview](docs/screenshots/dashboard_overview.png)

### Granger Causality Heatmap
![Causality Heatmap](docs/screenshots/causality_heatmap.png)

*Screenshots predate the dashboard redesign and the numbers in Results and Limitations.*

---

## Results and Limitations

Measured on 45 days of hourly data from real government monitors (Sep 27 to Nov 11, 2026), covering stubble season and Diwali, across the 7 locations. Reproduce with `python -m src.orchestration.backfill --days 45`, then `python -m src.orchestration.flows --causality` (Granger) and `python -m src.analytics.backtest` (forecast accuracy).

| Measure | Result |
|---------|--------|
| Real monitor PM2.5, mean over the window | 111 ug/m3 (OpenWeather model: 48) |
| Mean PM2.5 before Oct 15 vs after | 62 vs 148 ug/m3 |
| Correlation, monitor vs OpenWeather model PM2.5 (hourly, same station) | 0.37 |
| Granger tests run | 1,344 |
| Significant at p < 0.05 | 793 |
| Significant after Bonferroni correction | 425 |
| Wind speed to AQI | 63 of 192 tests at p < 0.05, only 3 after Bonferroni |
| Temperature and humidity to pollution | Significant almost everywhere, likely driven by the shared daily cycle |
| Prophet 24h forecast, mean absolute error (rolling backtest, 1,352 hourly forecasts) | 84.0 AQI points |
| Baseline: predict the last observed value | 65.0 |
| Baseline: same hour yesterday | 53.4 |
| Prophet 24h category accuracy | 36.7% (last value 57.0%, same hour yesterday 63.4%) |

What this means:
- **Prophet loses to both naive baselines on real data.** Its error is 30 to 60% higher than predicting yesterday's value, and it picks the right AQI category far less often. The earlier "Prophet matches baselines" reading came from OpenWeather model data that barely moved. Treat the forecast as unproven until it is improved or replaced.
- **The OpenWeather model badly understates Delhi's pollution.** It reads about half of the monitor values on average and tracks them weakly (r = 0.37). That is why the monitors are now the primary source and OpenWeather is shown only for comparison.
- **Many significant lags overstate the evidence.** Neighbouring lags are correlated, and the raw p < 0.05 count is not corrected for multiple testing. Granger tests show predictive value, not physical causation. The "wind decline raises AQI about 4 hours later" statement in advisories rests on a handful of tests that survive correction, so it is weak.
- **Stubble season.** PM2.5 more than doubled after Oct 15 (62 to 148 ug/m3). Hours with north-west wind averaged 157 ug/m3 against 130 otherwise, but wind direction is correlated with the season itself and with Diwali (Nov 8), and the day-level correlation is only 0.27 over 25 days. That is consistent with Punjab smoke, not proof of it.
- **AQI is computed from hourly PM2.5 only.** Official CPCB AQI uses 24-hour averages and the worst of several pollutants, so values here can differ from published ones. Gases that a monitor does not report are stored as 0.
- **Monitor data is unvalidated.** Some hours are missing (ITO has about 40% fewer than the other stations) and OpenAQ readings are not CPCB-validated.

---

## Future Improvements

- **Real-time streaming**: Replace batch ingestion with Kafka for live CPCB station feeds
- **Containerization**: Docker Compose for PostgreSQL + Prefect + Streamlit
- **Alerting**: WhatsApp/Telegram alerts when AQI breaches severity thresholds
- **Official CPCB feed**: Add the CPCB validated 24-hour averages for official AQI
- **Cloud deployment**: Prefect Cloud + BigQuery/Snowflake for scale
- **Model registry**: MLflow for Prophet model versioning and A/B testing
- **Mobile-first dashboard**: React Native app for on-the-go AQI monitoring
