from typing import Any
import streamlit as st
from components.budget_charts import render_budget_charts
from services.budget_service import compute_budget_breakdown
from utils.helpers import convert_to_inr, format_currency


def render_budget_page(state: dict[str, Any]) -> None:
    st.header("Budget Dashboard & Optimizer")
    currency = state.get("currency", "INR")
    inputs = state.get("inputs") or {}

    if not inputs:
        st.info("Configure a trip in **Plan Your Trip** first.")
        return

    current_budget_inr = float(inputs.get("budget_inr", 30000.0))
    adjusted_display = st.number_input(
        f"Adjust Total Budget ({currency})",
        min_value=100.0,
        value=float(round(current_budget_inr if currency == "INR" else current_budget_inr, 2)),
        step=500.0,
    )
    new_budget_inr = convert_to_inr(float(adjusted_display), currency)
    inputs["budget_inr"] = new_budget_inr
    state["inputs"] = inputs

    travellers = int(inputs.get("adults", 1)) + int(inputs.get("children", 0))
    sel_hotel = state.get("selected_hotel") or {}
    budget_obj = compute_budget_breakdown(
        total_budget_inr=new_budget_inr,
        days=int(inputs.get("num_days", 1)),
        travellers=travellers,
        itinerary_dict=state.get("itinerary"),
        selected_hotel_total_inr=sel_hotel.get("total_accommodation_inr"),
        accommodation_pref=inputs.get("accommodation_preference", "Standard hotel"),
        travel_prefs=inputs.get("travel_preferences"),
    )
    b = budget_obj.model_dump()
    state["budget"] = b

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Estimated Total", format_currency(b["estimated_total_inr"], currency))
    m2.metric("Remaining Budget", format_currency(b["remaining_budget_inr"], currency))
    m3.metric("Cost / Person", format_currency(b["cost_per_person_inr"], currency))
    m4.metric("Cost / Day", format_currency(b["cost_per_day_inr"], currency))

    st.write(f"**Budget Utilization:** {b['utilization_percent']}% | **Status:** {b['cost_type_label']}")

    if not b["is_within_budget"]:
        st.error("Estimated spend exceeds your budget. Suggested adjustments:")
        for alt in b.get("alternatives") or []:
            st.write(f"- {alt}")
    else:
        st.success("Estimated spend is within your budget (estimates only).")

    render_budget_charts(b, currency)