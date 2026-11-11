"""Terms of Service and Privacy Policy pages."""

import streamlit as st

from src.ui.theme import section

UPDATED = "Last updated: October 2026"


def render_terms() -> None:
    """Render the Terms of Service page."""
    st.title("Terms of Service")
    st.caption(UPDATED)
    st.markdown(
        """
Vayu is a portfolio and educational project that shows air quality readings, short-term forecasts
and an AI-written health advisory for Delhi NCR. By using this dashboard you agree to these terms.

#### Not medical or safety advice
The advisory text is written by an AI model from sensor and weather data. It can be wrong or out of
date. Do not rely on it for health decisions. For official air quality information use the Central
Pollution Control Board or your local authority, and speak to a doctor about health concerns.

#### About the data
- Air quality readings come from government monitors (CPCB, DPCC, IMD) published through OpenAQ. OpenWeather model output is shown only for comparison. Weather comes from Open-Meteo and OpenWeather.
- Monitor data can be delayed, missing or unvalidated. AQI here is computed from hourly PM2.5, so it can differ from official 24-hour AQI.
- Forecasts and anomaly flags are statistical estimates. Accuracy is not guaranteed and is reported on the Forecast tab.
- Granger causality results show predictive relationships in a limited data window. They do not prove physical causation.

#### Acceptable use
Do not attempt to disrupt the service, overload it with automated requests, or present the data as official measurements.

#### No warranty
The dashboard is provided as is, without warranties of any kind. To the extent the law allows, the
author is not liable for any loss arising from use of, or reliance on, the dashboard or its data.

#### Third-party data
Data from OpenWeatherMap, OpenAQ and Open-Meteo remains subject to their own terms and licences.

#### Changes
These terms may be updated. The date at the top shows the latest revision.
"""
    )


def render_privacy() -> None:
    """Render the Privacy Policy page."""
    st.title("Privacy Policy")
    st.caption(UPDATED)
    st.markdown(
        """
#### What this dashboard collects
Vayu has no accounts, sign-up forms or analytics code. It does not store information about visitors.
Filters you choose, such as station or date window, live in your browser session while the page is open.

#### Server logs
Whoever hosts the dashboard may keep standard web server logs, such as IP address and request time.
Those logs are controlled by the host, not by this application.

#### Data the pipeline processes
The pipeline works on environmental data only: air quality, weather and station readings for seven
fixed monitoring locations in Delhi NCR. It does not process personal data.

#### Third-party services
The pipeline server (not your browser) sends requests to these services:
- OpenWeatherMap, OpenAQ and Open-Meteo, with the coordinates of the seven monitoring locations.
- OpenAI, with a summary of current air quality, weather, anomalies and forecasts, to write the advisory.

None of these requests include information about dashboard visitors.

#### Cookies and browser storage
The dashboard sets no cookies of its own. The Streamlit framework may use browser storage to keep your
session working.

#### Your choices
Because the dashboard holds no personal information about you, there is nothing to access or delete.
If the host's logs concern you, contact the host.
"""
    )
