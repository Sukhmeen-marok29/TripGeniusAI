from typing import Any
import folium
import streamlit as st
from streamlit_folium import st_folium
from services.maps_service import MapsService
from services.osm_service import OSMPlacesService
from services.route_service import RouteService
from utils.helpers import format_currency


def render_trip_map(
    destination: str,
    weather: dict[str, Any] | None,
    hotels: list[dict[str, Any]],
    restaurants: list[dict[str, Any]],
    maps_service: MapsService | None = None,
    route_service: RouteService | None = None,
    osm_service: OSMPlacesService | None = None,
    state: dict[str, Any] | None = None,
    currency: str = "INR",
) -> None:
    loc = (weather or {}).get("location") or {}
    center_lat = loc.get("latitude")
    center_lng = loc.get("longitude")

    if not destination and state:
        destination = ((state.get("inputs") or {}).get("destination")) or ""

    if center_lat is None or center_lng is None:
        st.info(
            f"No coordinates loaded yet for '{destination or 'your destination'}'. "
            "Generate a trip plan or enter a destination below to geocode it."
        )
        manual_dest = st.text_input("Destination to locate on map", value=destination, key="map_manual_dest")
        if st.button("Locate Destination", key="map_locate_btn") and manual_dest.strip() and route_service:
            geo = route_service.geocode_place(manual_dest.strip())
            if geo and state is not None:
                state["weather"] = {
                    "available": True,
                    "location": {
                        "name": geo["name"],
                        "latitude": geo["lat"],
                        "longitude": geo["lng"],
                        "timezone": "auto",
                    },
                }
                st.rerun()
            else:
                st.warning("Could not locate that place name. Try a more specific city or town.")
        return

    lat_f = float(center_lat)
    lng_f = float(center_lng)

    if state is not None:
        state.setdefault("custom_places", [])
        state.setdefault("selected_place_names", [])

    custom_places: list[dict[str, Any]] = state.get("custom_places", []) if state else []
    selected_names: list[str] = state.get("selected_place_names", []) if state else []

    # --- Self-Selected Places & Route Builder ---
    with st.expander("Select Places to Visit & Track Route (Free OSM)", expanded=True):
        col_search, col_add = st.columns([2, 1])

        with col_search:
            if st.button("Discover Attractions via OpenStreetMap (Free)", key="osm_discover_attr_btn") and osm_service:
                with st.spinner(f"Fetching attractions in {destination}..."):
                    osm_res = osm_service.search_by_destination(
                        destination=destination,
                        category="attraction",
                        lat=lat_f,
                        lng=lng_f,
                        limit=12,
                    )
                if osm_res.get("available") and osm_res.get("items") and state is not None:
                    existing_map = {p["name"].lower(): p for p in state["custom_places"]}
                    for item in osm_res["items"]:
                        if item["name"].lower() not in existing_map:
                            state["custom_places"].append(item)
                    st.success(f"Loaded {len(osm_res['items'])} attractions from OpenStreetMap.")
                else:
                    st.warning(osm_res.get("message") or "No attractions returned.")

        with col_add:
            custom_place_input = st.text_input(
                "Add Custom Place Name",
                placeholder="e.g., Hadimba Temple, Mall Road",
                key="custom_place_input",
            )
            if st.button("Add Place", key="add_custom_place_btn") and custom_place_input.strip() and route_service and state is not None:
                with st.spinner("Locating place on OpenStreetMap..."):
                    geo = route_service.geocode_place(custom_place_input.strip(), destination_hint=destination)
                if geo:
                    already = [p for p in state["custom_places"] if p["name"].lower() == geo["name"].lower()]
                    if not already:
                        state["custom_places"].append(geo)
                    if geo["name"] not in state["selected_place_names"]:
                        state["selected_place_names"].append(geo["name"])
                    st.success(f"Added '{geo['name']}' to your route stops.")
                    st.rerun()
                else:
                    st.error("Could not find coordinates for that place. Try adding the city/area name.")

        all_candidate_places = list(custom_places)
        seen_names = {p["name"].lower() for p in all_candidate_places}
        for h in hotels[:5]:
            if h.get("name") and h["name"].lower() not in seen_names and h.get("lat") is not None:
                all_candidate_places.append(h)
                seen_names.add(h["name"].lower())
        for r in restaurants[:5]:
            if r.get("name") and r["name"].lower() not in seen_names and r.get("lat") is not None:
                all_candidate_places.append(r)
                seen_names.add(r["name"].lower())

        candidate_names = [p["name"] for p in all_candidate_places if p.get("name")]
        valid_defaults = [n for n in selected_names if n in candidate_names]

        chosen_stops = st.multiselect(
            "Choose & Order Places You Want to Visit (Route follows selection order)",
            options=candidate_names,
            default=valid_defaults,
            key="route_stop_selector",
        )
        if state is not None:
            state["selected_place_names"] = chosen_stops

        selected_place_objs = [
            p for name in chosen_stops for p in all_candidate_places if p.get("name") == name
        ]

        route_summary: dict[str, Any] = {}
        if route_service and selected_place_objs:
            speed_kmh = st.slider(
                "Estimated Travel Speed (km/h, for rough duration)",
                min_value=15,
                max_value=60,
                value=28,
                key="route_speed_slider",
            )
            route_summary = route_service.build_route_summary(
                selected_places=selected_place_objs,
                origin_lat=lat_f,
                origin_lng=lng_f,
                origin_label=destination or "Start",
                avg_speed_kmh=float(speed_kmh),
            )
            m1, m2, m3 = st.columns(3)
            m1.metric("Selected Stops", len(selected_place_objs))
            m2.metric("Est. Route Distance", f"{route_summary.get('total_est_km', 0.0):.1f} km")
            m3.metric("Est. Travel Time", f"{route_summary.get('total_est_minutes', 0)} mins")

            for leg in route_summary.get("legs") or []:
                st.write(
                    f"- **{leg['from']} → {leg['to']}**: ~{leg['est_road_km']:.1f} km "
                    f"(~{leg['est_minutes']} mins est.)"
                )
            st.caption(route_summary.get("disclaimer", ""))

    # --- Folium Map Rendering ---
    fmap = folium.Map(location=[lat_f, lng_f], zoom_start=12, control_scale=True)

    folium.Marker(
        [lat_f, lng_f],
        popup=f"<b>{destination}</b><br>Starting / Center Point",
        tooltip=f"{destination} (Center)",
        icon=folium.Icon(color="blue", icon="info-sign"),
    ).add_to(fmap)

    selected_set = {name.lower() for name in (state.get("selected_place_names") or [])} if state else set()

    for h in hotels:
        if h.get("lat") is not None and h.get("lng") is not None and h.get("name", "").lower() not in selected_set:
            h_lat, h_lng = float(h["lat"]), float(h["lng"])
            nightly = h.get("price_per_night_inr")
            price_line = (
                f"<br>Rate/Night: {format_currency(nightly, currency)}"
                if isinstance(nightly, (int, float))
                else "<br>Rate: Not provided by API"
            )
            folium.Marker(
                [h_lat, h_lng],
                popup=f"<b>Hotel: {h.get('name')}</b>{price_line}<br>Source: {h.get('source')}",
                tooltip=f"Hotel: {h.get('name')}",
                icon=folium.Icon(color="green", icon="home"),
            ).add_to(fmap)

    for r in restaurants:
        if r.get("lat") is not None and r.get("lng") is not None and r.get("name", "").lower() not in selected_set:
            r_lat, r_lng = float(r["lat"]), float(r["lng"])
            folium.Marker(
                [r_lat, r_lng],
                popup=f"<b>Restaurant: {r.get('name')}</b><br>Rating: {r.get('rating', 'N/A')}<br>Source: {r.get('source')}",
                tooltip=f"Restaurant: {r.get('name')}",
                icon=folium.Icon(color="orange", icon="cutlery"),
            ).add_to(fmap)

    route_points: list[list[float]] = [[lat_f, lng_f]]
    for idx, p in enumerate(selected_place_objs, start=1):
        if p.get("lat") is not None and p.get("lng") is not None:
            p_lat, p_lng = float(p["lat"]), float(p["lng"])
            route_points.append([p_lat, p_lng])
            folium.Marker(
                [p_lat, p_lng],
                popup=f"<b>Stop #{idx}: {p.get('name')}</b><br>{p.get('address', '')}",
                tooltip=f"#{idx}: {p.get('name')}",
                icon=folium.Icon(color="red", icon="flag"),
            ).add_to(fmap)

    if len(route_points) >= 2:
        folium.PolyLine(route_points, color="#2563EB", weight=4, opacity=0.85).add_to(fmap)

    st_folium(fmap, height=500, width="stretch")
    st.caption(
        f"Base map tiles: OpenStreetMap / Folium | Center ({lat_f:.4f}, {lng_f:.4f}). "
        "Red pins & blue route line show your selected stops in order."
    )