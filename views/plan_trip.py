from datetime import date, timedelta
from typing import Any
import streamlit as st
from config import (
    ACCOMMODATION_TYPES,
    FOOD_PREFERENCES,
    TRANSPORT_PREFERENCES,
    TRAVEL_PREFERENCES,
    TRAVEL_TYPES,
)
from services.budget_service import compute_budget_breakdown
from services.flight_service import FlightService
from services.gemini_service import GeminiService
from services.hotel_service import HotelService
from services.restaurant_service import RestaurantService
from services.weather_service import WeatherService
from utils.helpers import convert_to_inr
from utils.validators import validate_trip_inputs


def render_plan_trip_page(
    state: dict[str, Any],
    gemini_service: GeminiService,
    hotel_service: HotelService,
    flight_service: FlightService,
    weather_service: WeatherService,
    restaurant_service: RestaurantService,
) -> None:
    st.header("Plan Your Trip")
    currency = state.get("currency", "INR")
    existing = state.get("inputs") or {}

    with st.form("trip_planner_form"):
        col1, col2 = st.columns(2)
        with col1:
            starting_city = st.text_input("1. Starting City", value=existing.get("starting_city", "Chandigarh"))
            origin_iata = st.text_input("Origin IATA Code (optional, for flights)", value=existing.get("origin_iata", "IXC"))
            departure_date = st.date_input(
                "3. Departure Date",
                value=existing.get("departure_date") or (date.today() + timedelta(days=7)),
            )
            adults = st.number_input("6a. Number of Adults", min_value=1, max_value=20, value=int(existing.get("adults", 2)))
            budget_input = st.number_input(
                f"7. Total Budget ({currency})",
                min_value=100.0,
                value=float(existing.get("budget_display", 30000.0)),
                step=500.0,
            )
        with col2:
            destination = st.text_input("2. Destination City or Country", value=existing.get("destination", "Manali"))
            dest_iata = st.text_input("Destination IATA Code (optional, for flights/hotels)", value=existing.get("dest_iata", ""))
            return_date = st.date_input(
                "4. Return Date",
                value=existing.get("return_date") or (date.today() + timedelta(days=11)),
            )
            children = st.number_input("6b. Number of Children", min_value=0, max_value=15, value=int(existing.get("children", 0)))
            travel_type = st.selectbox(
                "8. Travel Type",
                options=TRAVEL_TYPES,
                index=TRAVEL_TYPES.index(existing.get("travel_type", "Couple")) if existing.get("travel_type") in TRAVEL_TYPES else 1,
            )

        computed_days = max(1, (return_date - departure_date).days + 1) if return_date >= departure_date else 1
        num_days = st.number_input("5. Number of Days", min_value=1, max_value=30, value=int(existing.get("num_days", computed_days)))

        travel_prefs = st.multiselect(
            "9. Travel Preferences",
            options=TRAVEL_PREFERENCES,
            default=existing.get("travel_preferences") or ["Nature", "Food exploration"],
        )

        col3, col4, col5 = st.columns(3)
        with col3:
            accommodation_pref = st.selectbox(
                "10. Accommodation Preference",
                options=ACCOMMODATION_TYPES,
                index=ACCOMMODATION_TYPES.index(existing.get("accommodation_preference", "Standard hotel"))
                if existing.get("accommodation_preference") in ACCOMMODATION_TYPES
                else 1,
            )
        with col4:
            transportation_pref = st.selectbox(
                "11. Transportation Preference",
                options=TRANSPORT_PREFERENCES,
                index=TRANSPORT_PREFERENCES.index(existing.get("transportation_preference", "Flexible / Mixed"))
                if existing.get("transportation_preference") in TRANSPORT_PREFERENCES
                else 6,
            )
        with col5:
            food_pref = st.selectbox(
                "12. Food Preference",
                options=FOOD_PREFERENCES,
                index=FOOD_PREFERENCES.index(existing.get("food_preference", "No restriction"))
                if existing.get("food_preference") in FOOD_PREFERENCES
                else 0,
            )

        additional_req = st.text_area(
            "13. Additional Requirements",
            value=existing.get("additional_requirements", ""),
            placeholder="Accessibility needs, pace preferences, specific landmarks, or budget constraints...",
        )

        submitted = st.form_submit_button("Generate Complete Travel Plan", type="primary")

    if submitted:
        budget_inr = convert_to_inr(float(budget_input), currency)
        payload = {
            "starting_city": starting_city,
            "origin_iata": origin_iata,
            "destination": destination,
            "dest_iata": dest_iata,
            "departure_date": departure_date,
            "return_date": return_date,
            "num_days": int(num_days),
            "adults": int(adults),
            "children": int(children),
            "budget_inr": budget_inr,
            "budget_display": float(budget_input),
            "travel_type": travel_type,
            "travel_preferences": travel_prefs,
            "accommodation_preference": accommodation_pref,
            "transportation_preference": transportation_pref,
            "food_preference": food_pref,
            "additional_requirements": additional_req,
        }

        is_valid, errors = validate_trip_inputs(payload)
        if not is_valid:
            for err in errors:
                st.error(err)
            return

        state["inputs"] = payload
        total_travellers = int(adults) + int(children)

        with st.spinner("Fetching weather, hotels, transport, restaurants, and AI itinerary..."):
            weather_res = weather_service.get_weather(destination, departure_date, return_date)
            state["weather"] = weather_res

            loc = weather_res.get("location") or {}
            lat = loc.get("latitude")
            lng = loc.get("longitude")

            hotel_res = hotel_service.search_hotels(
                destination=destination,
                check_in=departure_date,
                check_out=return_date,
                adults=int(adults),
                city_iata=dest_iata,
                lat=lat,
                lng=lng,
            )
            state["hotels"] = hotel_res.get("hotels") or []
            state["hotel_meta"] = hotel_res

            flight_res = flight_service.search_flights(
                origin_iata=origin_iata,
                destination_iata=dest_iata,
                departure_date=departure_date,
                return_date=return_date if return_date >= departure_date else None,
                adults=int(adults),
            )
            state["flights"] = flight_res

            rest_res = restaurant_service.search_restaurants(
                destination=destination,
                food_preference=food_pref,
                lat=lat,
                lng=lng,
            )
            state["restaurants"] = rest_res

            itin_res = gemini_service.generate_trip_plan(payload, weather_res)
            if itin_res.get("ok"):
                state["itinerary"] = itin_res["data"]
                state["itinerary_meta"] = itin_res
            else:
                st.warning(itin_res.get("error"))
                state["itinerary"] = None

            budget_obj = compute_budget_breakdown(
                total_budget_inr=budget_inr,
                days=int(num_days),
                travellers=total_travellers,
                itinerary_dict=state.get("itinerary"),
                accommodation_pref=accommodation_pref,
                travel_prefs=travel_prefs,
            )
            state["budget"] = budget_obj.model_dump()

        st.success("Trip planning completed. Explore the Itinerary, Hotels, Transport, Restaurants, Budget, and Map tabs/sections.")