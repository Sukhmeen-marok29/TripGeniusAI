import math
from typing import Any
import requests
from utils.helpers import TTLCache, make_cache_key, utc_now_iso


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2.0) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(radius_km * c, 2)


class RouteService:
    NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

    def __init__(self, cache: TTLCache) -> None:
        self.cache = cache

    def geocode_place(self, place_name: str, destination_hint: str = "") -> dict[str, Any] | None:
        clean_name = (place_name or "").strip()
        if not clean_name:
            return None

        query_str = f"{clean_name}, {destination_hint}".strip(", ") if destination_hint else clean_name
        key = make_cache_key("place_geo", {"q": query_str.lower()})
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        try:
            resp = requests.get(
                self.NOMINATIM_URL,
                params={"q": query_str, "format": "json", "limit": 1},
                headers={
                    "User-Agent": "TripGeniusAI/1.0 (BTech-Project; local-app)",
                    "Accept": "application/json",
                },
                timeout=10,
            )
            resp.raise_for_status()
            rows = resp.json() or []
            if rows:
                top = rows[0]
                loc = {
                    "name": clean_name,
                    "address": top.get("display_name", query_str),
                    "lat": float(top["lat"]),
                    "lng": float(top["lon"]),
                    "source": "OpenStreetMap Nominatim (Free)",
                }
                self.cache.set(key, loc)
                return loc
        except requests.RequestException:
            pass
        return None

    def build_route_summary(
        self,
        selected_places: list[dict[str, Any]],
        origin_lat: float | None = None,
        origin_lng: float | None = None,
        origin_label: str = "Destination Center",
        avg_speed_kmh: float = 28.0,
    ) -> dict[str, Any]:
        stops: list[dict[str, Any]] = []
        legs: list[dict[str, Any]] = []
        total_km = 0.0
        total_minutes = 0.0

        prev_lat: float | None = origin_lat
        prev_lng: float | None = origin_lng
        prev_name: str = origin_label

        for idx, place in enumerate(selected_places, start=1):
            p_lat = place.get("lat")
            p_lng = place.get("lng")
            p_name = place.get("name") or f"Stop {idx}"

            leg_km: float | None = None
            leg_mins: float | None = None
            if prev_lat is not None and prev_lng is not None and p_lat is not None and p_lng is not None:
                leg_km = haversine_km(float(prev_lat), float(prev_lng), float(p_lat), float(p_lng))
                # Road factor ~1.25x straight-line distance for rough estimate
                road_est_km = round(leg_km * 1.25, 2)
                leg_mins = round((road_est_km / max(10.0, avg_speed_kmh)) * 60.0)
                total_km += road_est_km
                total_minutes += leg_mins
                legs.append(
                    {
                        "from": prev_name,
                        "to": p_name,
                        "straight_km": leg_km,
                        "est_road_km": road_est_km,
                        "est_minutes": leg_mins,
                    }
                )

            stops.append(
                {
                    "order": idx,
                    "name": p_name,
                    "address": place.get("address", ""),
                    "lat": p_lat,
                    "lng": p_lng,
                    "est_road_km_from_prev": round(leg_km * 1.25, 2) if leg_km is not None else None,
                    "est_minutes_from_prev": leg_mins,
                    "source": place.get("source", "User Selected"),
                }
            )

            if p_lat is not None and p_lng is not None:
                prev_lat = float(p_lat)
                prev_lng = float(p_lng)
                prev_name = p_name

        return {
            "stops": stops,
            "legs": legs,
            "total_est_km": round(total_km, 2),
            "total_est_minutes": int(total_minutes),
            "avg_speed_kmh": avg_speed_kmh,
            "last_updated": utc_now_iso(),
            "disclaimer": "Distances and travel durations are approximate OpenStreetMap/Haversine estimates (not live GPS/traffic data).",
        }