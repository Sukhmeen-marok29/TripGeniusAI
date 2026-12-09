from typing import Any

import streamlit as st

from services.budget_service import compute_budget_breakdown
from services.gemini_service import GeminiService, compute_day_estimated_cost_inr
from utils.helpers import format_currency


def _as_dict(obj: Any) -> dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump") and callable(obj.model_dump):
        dumped = obj.model_dump()
        return dumped if isinstance(dumped, dict) else {}
    return {
        k: getattr(obj, k)
        for k in dir(obj)
        if not k.startswith("_") and not callable(getattr(obj, k))
    }


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return float(val)
    try:
        cleaned = str(val).replace("₹", "").replace(",", "").strip()
        return float(cleaned) if cleaned else default
    except (ValueError, TypeError):
        return default


def _normalize_items(slot_val: Any) -> list[dict[str, Any]]:
    if slot_val is None:
        return []
    if isinstance(slot_val, str):
        text = slot_val.strip()
        return [{"title": text}] if text else []
    if isinstance(slot_val, (list, tuple)):
        out: list[dict[str, Any]] = []
        for entry in slot_val:
            out.extend(_normalize_items(entry))
        return out
    as_d = _as_dict(slot_val)
    return [as_d] if as_d else []


def _render_slot(slot_title: str, items: Any, currency: str) -> None:
    st.markdown(f"**{slot_title}**")
    norm_items = _normalize_items(items)
    if not norm_items:
        st.caption("No items listed.")
        return
    for raw_item in norm_items:
        item = _as_dict(raw_item)
        fee = _to_float(item.get("estimated_entrance_fee_inr"), 0.0)
        title = item.get("title") or item.get("name") or "Activity"
        attraction = item.get("attraction_name") or item.get("location") or "—"
        duration = item.get("estimated_duration") or (
            f"{_to_float(item.get('duration_hours'), 0.0):g} hrs"
            if _to_float(item.get("duration_hours"), 0.0) > 0
            else "—"
        )
        distance = item.get("distance_from_previous") or "—"
        transport = item.get("recommended_transport") or "—"

        st.write(
            f"- **{title}** ({attraction}) — "
            f"Duration: {duration} | Distance: {distance} | "
            f"Transport: {transport} | Est. Fee: {format_currency(fee, currency)}"
        )
        notes = item.get("notes") or item.get("description")
        if notes:
            st.caption(str(notes))


def render_itinerary_page(state: dict[str, Any], gemini_service: GeminiService) -> None:
    st.header("AI-Generated Itinerary")
    currency = state.get("currency", "INR")
    inputs = _as_dict(state.get("inputs"))
    itinerary = _as_dict(state.get("itinerary"))

    days = itinerary.get("days")
    if not itinerary or not isinstance(days, list) or not days:
        st.info("No AI itinerary generated yet. Go to **Plan Your Trip** and generate a plan.")
        return

    meta = _as_dict(state.get("itinerary_meta"))
    st.caption(
        f"Source: Google Gemini ({meta.get('model', 'gemini')}) + Rule-Based Cost Calculator — Estimated costs only, not live booking data | "
        f"Last updated: {meta.get('last_updated', 'N/A')}"
    )
    st.subheader(itinerary.get("trip_title") or "Day-wise Itinerary")
    st.write(itinerary.get("destination_summary") or itinerary.get("summary") or "")

    total_est_all_days = 0.0
    for idx, raw_day in enumerate(days):
        day = _as_dict(raw_day)
        day_num = int(_to_float(day.get("day_number"), idx + 1))
        daily_est = compute_day_estimated_cost_inr(day, inputs)
        day["estimated_daily_cost_inr"] = daily_est
        total_est_all_days += daily_est

        with st.expander(
            f"Day {day_num}: {day.get('theme', 'Exploration')} — Est. Daily Cost: {format_currency(daily_est, currency)}",
            expanded=(idx == 0),
        ):
            _render_slot("Morning", day.get("morning"), currency)
            _render_slot("Afternoon", day.get("afternoon"), currency)
            _render_slot("Evening", day.get("evening"), currency)

            restaurants = _normalize_items(day.get("restaurants"))
            if restaurants:
                st.markdown("**Suggested Meals (Estimated)**")
                for raw_r in restaurants:
                    r = _as_dict(raw_r)
                    meal_cost = _to_float(r.get("estimated_meal_cost_inr"), 0.0)
                    r_name = r.get("name") or "Local Eatery"
                    r_area = r.get("area") or r.get("meal_type") or "Local"
                    r_cuisine = r.get("cuisine") or "Regional"
                    r_dietary = r.get("dietary_fit") or "General"
                    st.write(
                        f"- {r_name} ({r_area}, {r_cuisine}, {r_dietary}) — "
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
                    days[idx] = _as_dict(res["data"])
                    itinerary["days"] = days
                    state["itinerary"] = itinerary
                    travellers = int(_to_float(inputs.get("adults"), 1)) + int(_to_float(inputs.get("children"), 0))
                    sel_hotel = _as_dict(state.get("selected_hotel"))
                    budget_obj = compute_budget_breakdown(
                        total_budget_inr=_to_float(inputs.get("budget_inr"), 0.0),
                        days=int(_to_float(inputs.get("num_days"), len(days))),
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
        f"**Total Estimated Itinerary Spend (All {len(days)} Days):** "
        f"{format_currency(total_est_all_days, currency)} (Estimated; includes fees, meals, local transit & accommodation share)"
    )
