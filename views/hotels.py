from datetime import date, timedelta
from typing import Any
import streamlit as st
from components.hotel_cards import render_hotel_cards
from services.budget_service import compute_budget_breakdown
from services.hotel_service import HotelService
from services.route_service import RouteService
from utils.helpers import format_currency


def render_hotels_page(
    state: dict[str, Any],
    hotel_service: HotelService,
    route_service: RouteService | None = None,
) -> None:
    st.header("Hotel Finder & Area Selection")
    currency = state.get("currency", "INR")
    inputs = state.get("inputs") or {}

    default_dest = inputs.get("destination") or ""
    default_in = inputs.get("departure_date") or (date.today() + timedelta(days=7))
    default_out = inputs.get("return_date") or (default_in + timedelta(days=3))
    nights = (
        max(1, (default_out - default_in).days)
        if isinstance(default_in, date) and isinstance(default_out, date)
        else max(1, int(inputs.get("num_days", 3)))
    )

    # --- Area-Based Hotel Search ---
    st.subheader("1. Choose Area & Search Hotels")
    c1, c2 = st.columns([2, 2])
    with c1:
        dest_city = st.text_input(
            "Destination City",
            value=default_dest,
            placeholder="e.g., Amritsar, Manali, Jaipur",
            key="hotel_city_input",
        )
    with c2:
        preferred_area = st.text_input(
            "Preferred Area / Locality (Optional)",
            value=state.get("preferred_hotel_area", ""),
            placeholder="e.g., Near Golden Temple, Ranjit Avenue, Mall Road",
            key="hotel_area_input",
        )

    if st.button("Search Hotels in Selected Area", type="primary", key="search_area_hotels_btn"):
        if not dest_city.strip():
            st.warning("Please enter a destination city first.")
        else:
            clean_city = dest_city.strip()
            clean_area = preferred_area.strip()
            state["preferred_hotel_area"] = clean_area

            search_query_place = f"{clean_area}, {clean_city}" if clean_area else clean_city
            area_lat = ((state.get("weather") or {}).get("location") or {}).get("latitude")
            area_lng = ((state.get("weather") or {}).get("location") or {}).get("longitude")

            if clean_area and route_service is not None:
                with st.spinner(f"Locating area '{search_query_place}'..."):
                    geo = route_service.geocode_place(clean_area, destination_hint=clean_city)
                if geo:
                    area_lat = geo["lat"]
                    area_lng = geo["lng"]
                    st.info(f"Area located: **{geo['address']}** ({area_lat:.4f}, {area_lng:.4f})")
                else:
                    st.warning(f"Could not pinpoint '{clean_area}'; searching across {clean_city}.")

            check_in_dt = default_in if isinstance(default_in, date) else date.today()
            check_out_dt = default_out if isinstance(default_out, date) else (date.today() + timedelta(days=3))
            adults_cnt = int(inputs.get("adults", 2))
            iata_code = inputs.get("destination_iata", "")

            with st.spinner(f"Searching hotels near {search_query_place}..."):
                res = hotel_service.search_hotels(
                    destination=search_query_place,
                    check_in=check_in_dt,
                    check_out=check_out_dt,
                    adults=adults_cnt,
                    city_iata=iata_code,
                    lat=area_lat,
                    lng=area_lng,
                )
                hotels_found = res.get("hotels") or []
                used_label = search_query_place

                # Fallback to main city if area-specific query returned no hotels
                if not hotels_found and clean_area:
                    city_res = hotel_service.search_hotels(
                        destination=clean_city,
                        check_in=check_in_dt,
                        check_out=check_out_dt,
                        adults=adults_cnt,
                        city_iata=iata_code,
                        lat=area_lat,
                        lng=area_lng,
                    )
                    if city_res.get("hotels"):
                        hotels_found = city_res["hotels"]
                        res = city_res
                        used_label = f"{clean_city} (fallback from '{clean_area}')"

            state["hotels"] = hotels_found
            state["hotels_meta"] = {
                "sources": res.get("sources") or [],
                "messages": res.get("messages") or [],
                "last_updated": res.get("last_updated", ""),
                "area": used_label,
            }
            st.rerun()

    hotels = state.get("hotels") or []
    meta = state.get("hotels_meta") or {}
    sources = ", ".join(meta.get("sources") or []) or "None"
    st.caption(
        f"Area: {meta.get('area') or default_dest or 'Not set'} | "
        f"Sources: {sources} | Last updated: {meta.get('last_updated', 'N/A')}"
    )

    for msg in meta.get("messages") or []:
        st.warning(msg)

    # --- Add / Select Custom Hotel Manually ---
    with st.expander("Or Enter & Select Your Own Hotel Manually", expanded=False):
        mc1, mc2, mc3 = st.columns([2, 2, 1])
        with mc1:
            custom_hotel_name = st.text_input(
                "Hotel / Homestay Name",
                placeholder="e.g., Hotel Heritage Inn",
                key="custom_hotel_name",
            )
        with mc2:
            custom_hotel_area = st.text_input(
                "Area / Address",
                value=preferred_area or default_dest,
                placeholder="e.g., Near Golden Temple, Amritsar",
                key="custom_hotel_area",
            )
        with mc3:
            custom_nightly_inr = st.number_input(
                "Est. Nightly Rate (INR, 0 if unknown)",
                min_value=0.0,
                value=0.0,
                step=250.0,
                key="custom_hotel_rate",
            )

        if st.button("Save & Select This Hotel", key="save_custom_hotel_btn"):
            if not custom_hotel_name.strip():
                st.warning("Enter a hotel name.")
            else:
                h_lat, h_lng = None, None
                if route_service is not None:
                    geo_h = route_service.geocode_place(
                        f"{custom_hotel_name.strip()}, {custom_hotel_area.strip()}".strip(", ")
                    )
                    if geo_h:
                        h_lat, h_lng = geo_h["lat"], geo_h["lng"]

                total_stay = round(custom_nightly_inr * nights, 2) if custom_nightly_inr > 0 else None
                custom_obj = {
                    "name": custom_hotel_name.strip(),
                    "address": custom_hotel_area.strip() or dest_city.strip(),
                    "lat": h_lat,
                    "lng": h_lng,
                    "price_per_night_inr": custom_nightly_inr if custom_nightly_inr > 0 else None,
                    "total_accommodation_inr": total_stay,
                    "price_verified": False,
                    "rating": None,
                    "review_count": None,
                    "room_availability": "User-entered property",
                    "photo_url": "",
                    "facilities": ["User-selected property"],
                    "check_in_out": "Verify with property",
                    "cancellation_policy": "Verify with property",
                    "distance_from_attractions": "See Interactive Map",
                    "booking_url": "",
                    "source": "User Selected (Custom Entry)",
                }
                state["hotels"] = [custom_obj, *hotels]
                state["selected_hotel"] = custom_obj
                _recompute_budget_with_hotel(state, custom_obj, nights)
                st.success(f"Selected **{custom_obj['name']}** in **{custom_obj['address']}**.")
                st.rerun()

    # --- Select from Discovered Hotels ---
    selected_hotel = state.get("selected_hotel")
    if selected_hotel:
        rate_txt = (
            f" ({format_currency(selected_hotel['price_per_night_inr'], currency)}/night est.)"
            if isinstance(selected_hotel.get("price_per_night_inr"), (int, float))
            else " (Rate not provided by OSM)"
        )
        st.success(
            f"Currently Selected Hotel: **{selected_hotel.get('name')}** — "
            f"{selected_hotel.get('address', '')}{rate_txt}"
        )

    if not hotels:
        st.info("Enter a city and preferred area above, then click **Search Hotels in Selected Area**.")
        return

    st.subheader("2. Select Your Preferred Hotel")
    hotel_labels = [f"{h.get('name')} — {h.get('address', '')}" for h in hotels]
    chosen_idx = st.selectbox(
        "Choose a hotel from the search results to set as your stay",
        options=list(range(len(hotels))),
        format_func=lambda i: hotel_labels[i],
        key="hotel_picker_selectbox",
    )
    if st.button("Confirm Selected Hotel", key="confirm_selected_hotel_btn"):
        picked = hotels[chosen_idx]
        state["selected_hotel"] = picked
        _recompute_budget_with_hotel(state, picked, nights)
        st.success(f"Confirmed **{picked.get('name')}** as your hotel!")
        st.rerun()

    # Sort & Display Cards
    sort_by = st.selectbox(
        "Sort displayed hotels by",
        ["Default API Order", "Price (Low to High)", "Rating (High to Low)"],
        key="hotel_sort_select",
    )
    sorted_hotels = list(hotels)
    if sort_by == "Price (Low to High)":
        sorted_hotels.sort(
            key=lambda x: x["price_per_night_inr"]
            if isinstance(x.get("price_per_night_inr"), (int, float))
            else 10**12
        )
    elif sort_by == "Rating (High to Low)":
        sorted_hotels.sort(
            key=lambda x: x["rating"] if isinstance(x.get("rating"), (int, float)) else -1,
            reverse=True,
        )

    render_hotel_cards(sorted_hotels, currency=currency, state=state)


def _recompute_budget_with_hotel(state: dict[str, Any], hotel_obj: dict[str, Any], nights: int) -> None:
    inputs = state.get("inputs") or {}
    itinerary = state.get("itinerary")
    if not inputs:
        return
    travellers = max(1, int(inputs.get("adults", 1)) + int(inputs.get("children", 0)))
    budget_obj = compute_budget_breakdown(
        total_budget_inr=float(inputs.get("budget_inr", 0.0)),
        days=int(inputs.get("num_days", nights)),
        travellers=travellers,
        itinerary_dict=itinerary,
        selected_hotel_total_inr=hotel_obj.get("total_accommodation_inr"),
        accommodation_pref=inputs.get("accommodation_preference", "Standard hotel"),
        travel_prefs=inputs.get("travel_preferences"),
    )
    state["budget"] = budget_obj.model_dump()