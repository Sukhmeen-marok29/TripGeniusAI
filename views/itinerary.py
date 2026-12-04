from typing import Any
import streamlit as st
from services.budget_service import compute_budget_breakdown
from services.gemini_service import GeminiService, compute_day_estimated_cost_inr
from utils.helpers import format_currency


def _render_slot(slot_title: str, items: list[dict[str, Any]], currency: str) -> None:
    st.markdown(f"**{slot_title}**")
    if not items:
        st.caption("No items listed.")
        return
    for item in items:
        fee = float(item.get("estimated_entrance_fee_inr") or 0.0)
        st.write(
            f"- **{item.get('title')}** ({item.get('attraction_name')}) — "
            f"Duration: {item.get('estimated_duration')} | Distance: {item.get('distance_from_previous')} | "
            f"Transport: {item.get('recommended_transport')} | Est. Fee: {format_currency(fee, currency)}"
        )
        if item.get("notes"):
            st.caption(item["notes"])


def render_itinerary_page(state: dict[str, Any], gemini_service: GeminiService) -> None:
    st.header("AI-Generated Itinerary")
    currency = state.get("currency", "INR")
    inputs = state.get("inputs") or {}
    itinerary = state.get("itinerary")

    if not itinerary or not itinerary.get("days"):
        st.info("No AI itinerary generated yet. Go to **Plan Your Trip** and generate a plan.")
        return

    meta = state.get("itinerary_meta") or {}
    st.caption(
        f"Source: Google Gemini ({meta.get('model', 'gemini')}) + Rule-Based Cost Calculator — Estimated costs only, not live booking data | "
        f"Last updated: {meta.get('last_updated', 'N/A')}"
    )
    st.subheader(itinerary.get("trip_title") or "Day-wise Itinerary")
    st.write(itinerary.get("destination_summary") or "")

    total_est_all_days = 0.0
    for idx, day in enumerate(itinerary["days"]):
        day_num = int(day.get("day_number") or (idx + 1))
        daily_est = compute_day_estimated_cost_inr(day, inputs)
        day["estimated_daily_cost_inr"] = daily_est
        total_est_all_days += daily_est

        with st.expander(
            f"Day {day_num}: {day.get('theme', 'Exploration')} — Est. Daily Cost: {format_currency(daily_est, currency)}",
            expanded=(idx == 0),
        ):
            _render_slot("Morning", day.get("morning") or [], currency)
            _render_slot("Afternoon", day.get("afternoon") or [], currency)
            _render_slot("Evening", day.get("evening") or [], currency)

            restaurants = day.get("restaurants") or []
            if restaurants:
                st.markdown("**Suggested Meals (Estimated)**")
                for r in restaurants:
                    meal_cost = float(r.get("estimated_meal_cost_inr") or 0.0)
                    st.write(
                        f"- {r.get('name')} ({r.get('area')}, {r.get('cuisine')}, {r.get('dietary_fit')}) — "
                        f"~{format_currency(meal_cost, currency)}/person"
                    )

            mod_text = st.text_input(
                f"Modify Day {day_num} instructions",
                key=f"mod_instr_{day_num}",
                placeholder="e.g., Make it less rushed, add a café, or shift outdoor stops to morning",
            )
            if st.button(f"Regenerate Day {day_num}", key=f"regen_day_{day_num}"):
                with st.spinner(f"Updating Day {day_num} via Gemini..."):
                    res = gemini_service.regenerate_single_day(inputs, day_num, mod_text, day)
                if res.get("ok") and res.get("data"):
                    itinerary["days"][idx] = res["data"]
                    state["itinerary"] = itinerary
                    travellers = int(inputs.get("adults", 1)) + int(inputs.get("children", 0))
                    sel_hotel = state.get("selected_hotel") or {}
                    budget_obj = compute_budget_breakdown(
                        total_budget_inr=float(inputs.get("budget_inr", 0.0)),
                        days=int(inputs.get("num_days", len(itinerary["days"]))),
                        travellers=travellers,
                        itinerary_dict=itinerary,
                        selected_hotel_total_inr=sel_hotel.get("total_accommodation_inr"),
                        accommodation_pref=inputs.get("accommodation_preference", "Standard hotel"),
                        travel_prefs=inputs.get("travel_preferences"),
                    )
                    state["budget"] = budget_obj.model_dump()
                    st.rerun()
                else:
                    st.error(res.get("error") or "Could not regenerate day.")

    st.info(
        f"**Total Estimated Itinerary Spend (All {len(itinerary['days'])} Days):** "
        f"{format_currency(total_est_all_days, currency)} (Estimated; includes fees, meals, local transit & accommodation share)"
    )