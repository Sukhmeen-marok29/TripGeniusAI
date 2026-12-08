import os
import shutil
import uuid
from typing import Any
import streamlit as st
from components.dashboard import render_home_dashboard
from components.maps import render_trip_map
from components.sidebar import render_sidebar
from config import get_config
from database.mongodb import MongoStore
from services.flight_service import FlightService
from services.gemini_service import GeminiService
from services.hotel_service import HotelService
from services.maps_service import MapsService
from services.restaurant_service import RestaurantService
from services.weather_service import WeatherService
from utils.helpers import TTLCache, utc_now_iso
from views.ai_assistant import render_ai_assistant_page
from views.budget import render_budget_page
from views.hotels import render_hotels_page
from views.itinerary import render_itinerary_page
from views.plan_trip import render_plan_trip_page
from views.restaurants import render_restaurants_page
from views.transport import render_transport_page
from services.route_service import RouteService
st.set_page_config(
    page_title="TripGenius AI – Smart Travel & Budget Planner",
    page_icon="✈️",
    layout="wide",
)

base_dir = os.path.dirname(__file__)
css_path = os.path.join(base_dir, "assets", "styles.css")
if os.path.exists(css_path):
    with open(css_path, "r", encoding="utf-8") as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

# Prevent Streamlit from treating helper view modules as empty multipage routes
legacy_pages_dir = os.path.join(base_dir, "pages")
views_dir = os.path.join(base_dir, "views")
if os.path.isdir(legacy_pages_dir):
    os.makedirs(views_dir, exist_ok=True)
    for fname in os.listdir(legacy_pages_dir):
        if fname.endswith(".py"):
            src = os.path.join(legacy_pages_dir, fname)
            dst = os.path.join(views_dir, fname.replace(" ", "_").lower())
            if not os.path.exists(dst):
                shutil.move(src, dst)
    shutil.rmtree(os.path.join(legacy_pages_dir, "__pycache__"), ignore_errors=True)
    try:
        os.rmdir(legacy_pages_dir)
    except OSError:
        pass

config = get_config()

if "cache" not in st.session_state:
    st.session_state.cache = TTLCache(default_ttl=config.cache_ttl_seconds)
if "store" not in st.session_state:
    st.session_state.store = MongoStore(config)
if "trip_state" not in st.session_state:
    st.session_state.trip_state = {
        "currency": "INR",
        "inputs": {},
        "itinerary": None,
        "budget": None,
        "hotels": [],
        "flights": {},
        "restaurants": {},
        "weather": {},
        "chat_messages": [],
    }

cache: TTLCache = st.session_state.cache
store: MongoStore = st.session_state.store
state: dict[str, Any] = st.session_state.trip_state

route_service = RouteService( cache)
maps_service = MapsService(config, cache)
gemini_service = GeminiService(config)
hotel_service = HotelService(config, cache, maps_service)
flight_service = FlightService(config, cache)
weather_service = WeatherService(config, cache)
restaurant_service = RestaurantService(config, maps_service)

render_sidebar(config, store, state)

nav_sections = [
    "Home Dashboard",
    "Plan Your Trip",
    "AI-Generated Itinerary",
    "Hotel Finder",
    "Flight and Transportation",
    "Restaurants",
    "Attractions and Activities",
    "Budget Dashboard",
    "Interactive Map",
    "AI Travel Chatbot",
    "Saved Trips",
]

selected_section = st.radio("Navigation", options=nav_sections, horizontal=True, label_visibility="collapsed")

if selected_section == "Home Dashboard":
    render_home_dashboard(state)
elif selected_section == "Plan Your Trip":
    render_plan_trip_page(state, gemini_service, hotel_service, flight_service, weather_service, restaurant_service)
elif selected_section == "AI-Generated Itinerary":
    render_itinerary_page(state, gemini_service)
elif selected_section == "Hotel Finder":
    render_hotels_page(state, hotel_service, route_service=route_service)
elif selected_section == "Flight and Transportation":
    render_transport_page(state, flight_service)
elif selected_section == "Restaurants":
    render_restaurants_page(state, restaurant_service)
elif selected_section == "Attractions and Activities":
    st.header("Attractions & Activities")
    itin = state.get("itinerary") or {}
    days = itin.get("days") or []
    if not days:
        st.info("Generate a trip itinerary first to view recommended attractions and activities.")
    else:
        for d in days:
            st.subheader(f"Day {d.get('day_number')}: {d.get('theme')}")
            for slot in ("morning", "afternoon", "evening"):
                for act in d.get(slot) or []:
                    st.write(
                        f"- **[{slot.title()}] {act.get('attraction_name')}** — {act.get('title')} "
                        f"({act.get('estimated_duration')}, Est. fee: ₹{float(act.get('estimated_entrance_fee_inr') or 0):,.0f})"
                    )
elif selected_section == "Budget Dashboard":
    render_budget_page(state)
elif selected_section == "Interactive Map":
    st.header("Interactive Map")
    dest = ((state.get("inputs") or {}).get("destination")) or ""
    render_trip_map(
        dest,
        state.get("weather"),
        state.get("hotels") or [],
        (state.get("restaurants") or {}).get("restaurants") or [],
        maps_service=maps_service,
        currency=state.get("currency", "INR"),
    )
elif selected_section == "AI Travel Chatbot":
    render_ai_assistant_page(state, gemini_service)
elif selected_section == "Saved Trips":
    st.header("Saved Trips")
    inputs = state.get("inputs") or {}
    if inputs.get("destination"):
        trip_label = st.text_input("Trip Label", value=f"{inputs.get('starting_city')} to {inputs.get('destination')}")
        if st.button("Save Current Trip"):
            doc = {
                "trip_id": str(uuid.uuid4())[:8],
                "label": trip_label,
                "created_at": utc_now_iso(),
                "inputs": {k: str(v) if hasattr(v, "isoformat") else v for k, v in inputs.items()},
                "itinerary": state.get("itinerary"),
                "budget": state.get("budget"),
                "hotels": state.get("hotels"),
                "weather": state.get("weather"),
            }
            ok, msg = store.save_trip(doc)
            if ok:
                st.success(msg)
            else:
                st.error(msg)
elif selected_section == "Interactive Map":
    st.header("Interactive Map & Route Tracker")
    dest = ((state.get("inputs") or {}).get("destination")) or ""
    render_trip_map(
        dest,
        state.get("weather"),
        state.get("hotels") or [],
        (state.get("restaurants") or {}).get("restaurants") or [],
        maps_service=maps_service,
        route_service=route_service,
        osm_service=hotel_service.osm_service,
        state=state,
        currency=state.get("currency", "INR"),
    )
    saved_list = store.list_trips()
    if not saved_list:
        st.info("No saved trips found.")
    for item in saved_list:
        tid = item.get("trip_id")
        with st.container(border=True):
            c1, c2, c3 = st.columns([3, 1, 1])
            c1.write(f"**{item.get('label') or tid}** — Updated: {item.get('updated_at')}")
            if c2.button("Load", key=f"load_{tid}"):
                state["inputs"] = item.get("inputs") or {}
                state["itinerary"] = item.get("itinerary")
                state["budget"] = item.get("budget")
                state["hotels"] = item.get("hotels") or []
                state["weather"] = item.get("weather") or {}
                st.success("Loaded trip into active session.")
                st.rerun()
            if c3.button("Delete", key=f"del_{tid}"):
                store.delete_trip(tid)
                st.rerun()