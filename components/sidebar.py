from typing import Any
import streamlit as st
from config import AppConfig, CURRENCY_RATES_FROM_INR
from database.mongodb import MongoStore


def render_sidebar(config: AppConfig, store: MongoStore, state: dict[str, Any]) -> None:
    with st.sidebar:
        st.markdown("## TripGenius AI")
        st.caption("Smart Travel & Budget Planner")

        currency = st.selectbox(
            "Display Currency",
            options=list(CURRENCY_RATES_FROM_INR.keys()),
            index=list(CURRENCY_RATES_FROM_INR.keys()).index(state.get("currency", "INR")),
        )
        state["currency"] = currency

        st.divider()
        st.markdown("### Integration Status")
        st.write(f"- **Gemini AI:** {'Configured' if config.has_gemini else 'Missing GEMINI_API_KEY'}")
        st.write(f"- **Amadeus Travel:** {'Configured' if config.has_amadeus else 'Not configured'}")
        st.write(f"- **Google Maps:** {'Configured' if config.has_google_maps else 'Not configured'}")
        st.write(f"- **Open-Meteo Weather:** Active (No key required)")
        st.write(f"- **MongoDB:** {'Connected' if store.is_connected else 'Session memory fallback'}")

        inputs = state.get("inputs") or {}
        if inputs.get("destination"):
            st.divider()
            st.markdown("### Active Trip")
            st.write(f"**Route:** {inputs.get('starting_city')} → {inputs.get('destination')}")
            st.write(f"**Days:** {inputs.get('num_days')} | **Travellers:** {int(inputs.get('adults', 1)) + int(inputs.get('children', 0))}")