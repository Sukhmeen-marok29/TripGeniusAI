from typing import Any
import streamlit as st
from components.budget_charts import render_budget_charts
from utils.helpers import format_currency


def render_home_dashboard(state: dict[str, Any]) -> None:
    currency = state.get("currency", "INR")
    inputs = state.get("inputs") or {}
    budget = state.get("budget") or {}
    weather = state.get("weather") or {}
    hotels = state.get("hotels") or []

    st.markdown(
        """
        <div class="tg-hero">
            <h1>TripGenius AI – Smart Travel & Budget Planner</h1>
            <p>AI-powered itineraries, transparent budget optimization, live weather, and real API-backed hotels, flights, and restaurants.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not inputs:
        st.info("No active trip configured yet. Open **Plan Your Trip** to enter your route, dates, budget, and preferences.")
        return

    st.markdown(f"### Active Trip: {inputs.get('starting_city')} → {inputs.get('destination')}")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Budget", format_currency(float(inputs.get("budget_inr", 0.0)), currency))
    c2.metric("Estimated Spend", format_currency(float(budget.get("estimated_total_inr", 0.0)), currency))
    c3.metric("Remaining Budget", format_currency(float(budget.get("remaining_budget_inr", 0.0)), currency))
    c4.metric("Budget Utilization", f"{budget.get('utilization_percent', 0.0)}%")

    if budget and not budget.get("is_within_budget", True):
        st.error("Estimated trip expenses currently exceed your total budget. See Budget Dashboard for alternatives.")
    elif budget:
        st.success("Estimated trip expenses are currently within your total budget (estimates only; verify live rates).")

    col_w, col_h = st.columns(2)
    with col_w:
        st.markdown("#### Weather Snapshot (Open-Meteo)")
        if weather.get("available"):
            cur = weather.get("current") or {}
            st.write(f"**Current:** {cur.get('temperature_c')}°C — {cur.get('condition')}")
            st.write(f"**Humidity:** {cur.get('humidity_pct')}% | **Wind:** {cur.get('wind_speed_kmh')} km/h")
            st.caption(f"Source: {weather.get('source')} | Updated: {weather.get('last_updated')}")
        else:
            st.write(weather.get("error") or "Weather data not fetched yet.")

    with col_h:
        st.markdown("#### Hotels Found")
        st.write(f"**Returned Hotels:** {len(hotels)}")
        if state.get("selected_hotel"):
            st.write(f"**Selected Hotel:** {state['selected_hotel'].get('name')}")
        else:
            st.write("**Selected Hotel:** None selected yet")

    if budget:
        render_budget_charts(budget, currency)