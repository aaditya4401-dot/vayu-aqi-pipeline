"""Which data source the analytics layer treats as the primary AQI record.

Real CPCB/DPCC/IMD station readings (via OpenAQ) are primary. OpenWeather's gridded
model output is kept alongside as a secondary source for cross-checking only.
"""

import os

PRIMARY_AQI_SOURCE: str = os.getenv("AQI_PRIMARY_SOURCE", "openaq_cpcb")
SECONDARY_AQI_SOURCE: str = "openweathermap"
