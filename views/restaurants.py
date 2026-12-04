from typing import Any
import streamlit as st
from config import FOOD_PREFERENCES
from services.restaurant_service import RestaurantService


def render_restaurants_page(state: dict[str, Any], restaurant_service: RestaurantService) -> None:
    st.header("Restaurants & Food Recommendations")
    inputs = state.get("inputs") or {}
    destination = inputs.get("destination") or ""

    col1, col2 = st.columns([2, 1])
    with col1:
        dest_input = st.text_input("Destination", value=destination)
    with col2:
        pref_idx = (
            FOOD_PREFERENCES.index(inputs.get("food_preference", "No restriction"))
            if inputs.get("food_preference") in FOOD_PREFERENCES
            else 0
        )
        food_pref = st.selectbox("Dietary Preference", options=FOOD_PREFERENCES, index=pref_idx)

    if st.button("Search Restaurants via Google Places"):
        if not dest_input.strip():
            st.warning("Enter a destination first.")
        else:
            loc = ((state.get("weather") or {}).get("location")) or {}
            with st.spinner("Searching restaurants..."):
                state["restaurants"] = restaurant_service.search_restaurants(
                    dest_input.strip(),
                    food_pref,
                    lat=loc.get("latitude"),
                    lng=loc.get("longitude"),
                )

    rest_data = state.get("restaurants") or {}
    if rest_data.get("message"):
        st.info(rest_data["message"])
    if rest_data.get("last_updated"):
        st.caption(f"Source: {rest_data.get('source')} | Last updated: {rest_data.get('last_updated')}")

    for r in rest_data.get("restaurants") or []:
        with st.container(border=True):
            st.markdown(f"### {r.get('name')}")
            st.write(f"**Address:** {r.get('location')}")
            st.write(
                f"**Rating:** {r.get('rating')} ({r.get('review_count', 0)} reviews) | "
                f"**Price Level:** {r.get('price_range')} | **Hours Status:** {r.get('opening_hours')}"
            )
            st.caption(f"Dietary filter applied: {r.get('dietary_filter')} | Source: {r.get('source')}")
            if r.get("website_or_map"):
                st.link_button("View on Google Maps", r["website_or_map"])