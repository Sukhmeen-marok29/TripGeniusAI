from __future__ import annotations

import json
from typing import Any

from config import AppConfig
from services.maps_service import MapsService
from services.osm_service import OSMPlacesService
from utils.helpers import utc_now_iso


class RestaurantService:
    def __init__(
        self,
        config: AppConfig,
        maps_service: MapsService,
        gemini_service: Any = None,
    ) -> None:
        self.config = config
        self.maps_service = maps_service
        self.osm_service = OSMPlacesService(maps_service.cache)
        self.gemini_service = gemini_service

    def _gemini_restaurant_fallback(
        self,
        destination: str,
        food_preference: str = "No restriction",
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        if self.gemini_service is None or not hasattr(self.gemini_service, "chat_with_context"):
            return []

        diet_note = (
            f" suitable for '{food_preference}' diners"
            if food_preference and food_preference != "No restriction"
            else ""
        )
        prompt = (
            f"List up to {limit} well-known real restaurants or popular local eateries in "
            f"{destination}{diet_note}. Return ONLY a valid JSON array of objects with keys: "
            "name, location, cuisine, price_range, opening_hours."
        )
        try:
            res = self.gemini_service.chat_with_context(prompt, {})
            text = (res.get("text") or "").strip() if isinstance(res, dict) else ""
            start, end = text.find("["), text.rfind("]")
            if start == -1 or end == -1:
                return []
            parsed = json.loads(text[start : end + 1])
            if not isinstance(parsed, list):
                return []

            items: list[dict[str, Any]] = []
            for row in parsed[:limit]:
                if not isinstance(row, dict) or not row.get("name"):
                    continue
                items.append(
                    {
                        "name": str(row["name"]).strip(),
                        "location": str(row.get("location") or destination).strip(),
                        "rating": "N/A (AI)",
                        "review_count": 0,
                        "cuisine": str(row.get("cuisine") or "Local & Multi-Cuisine").strip(),
                        "dietary_filter": food_preference,
                        "price_range": str(row.get("price_range") or "Estimated").strip(),
                        "opening_hours": str(row.get("opening_hours") or "Varies").strip(),
                        "facilities": ["AI-suggested place (verify hours & availability)"],
                        "lat": None,
                        "lng": None,
                        "website_or_map": "",
                        "source": "Google Gemini (Fallback — Estimated)",
                    }
                )
            return items
        except Exception:
            return []

    def search_restaurants(
        self,
        destination: str,
        food_preference: str = "No restriction",
        lat: float | None = None,
        lng: float | None = None,
    ) -> dict[str, Any]:
        clean_dest = (destination or "").strip()
        if not clean_dest:
            return {
                "available": False,
                "restaurants": [],
                "source": "OpenStreetMap (Free)",
                "last_updated": utc_now_iso(),
                "message": "Enter a destination to search for restaurants.",
            }

        if self.config.has_google_maps:
            diet_prefix = (
                f"{food_preference} "
                if food_preference and food_preference != "No restriction"
                else ""
            )
            res = self.maps_service.search_places(
                query=f"{diet_prefix}restaurants in {clean_dest}".strip(),
                lat=lat,
                lng=lng,
                place_type="restaurant",
                limit=10,
            )
            restaurants: list[dict[str, Any]] = []
            for p in res.get("places") or []:
                restaurants.append(
                    {
                        "name": p["name"],
                        "location": p["address"],
                        "rating": p.get("rating", "N/A"),
                        "review_count": p.get("user_ratings_total", 0),
                        "cuisine": ", ".join(p.get("types") or []) or "Restaurant",
                        "dietary_filter": food_preference,
                        "price_range": p.get("price_range", "Not provided by API"),
                        "opening_hours": p.get("opening_hours", "Not provided by API"),
                        "facilities": ["Not provided by Places search summary"],
                        "lat": p.get("lat"),
                        "lng": p.get("lng"),
                        "website_or_map": p.get("maps_url", ""),
                        "source": "Google Maps Places API",
                    }
                )
            return {
                "available": res.get("available", False),
                "restaurants": restaurants,
                "source": "Google Maps Places API",
                "last_updated": utc_now_iso(),
                "message": res.get("message", ""),
            }

        osm_res = self.osm_service.search_by_destination(
            destination=clean_dest,
            category="restaurant",
            lat=lat,
            lng=lng,
            dietary_filter=food_preference,
            limit=12,
        )
        restaurants = []
        for item in osm_res.get("items") or []:
            restaurants.append(
                {
                    "name": item["name"],
                    "location": item["address"],
                    "rating": "N/A (OSM)",
                    "review_count": 0,
                    "cuisine": item.get("cuisine", "Not listed on OSM"),
                    "dietary_filter": food_preference,
                    "price_range": "Not listed on OSM",
                    "opening_hours": item.get("opening_hours", "Not listed on OSM"),
                    "facilities": ["Listed on OpenStreetMap"],
                    "lat": item.get("lat"),
                    "lng": item.get("lng"),
                    "website_or_map": item.get("website") or item.get("maps_url") or "",
                    "source": item.get("source", "OpenStreetMap (Free)"),
                }
            )

        if restaurants:
            return {
                "available": True,
                "restaurants": restaurants,
                "source": osm_res.get("source", "OpenStreetMap (Free)"),
                "last_updated": utc_now_iso(),
                "message": osm_res.get("message", ""),
            }

        fallback_restaurants = self._gemini_restaurant_fallback(
            destination=clean_dest,
            food_preference=food_preference,
            limit=8,
        )
        if fallback_restaurants:
            return {
                "available": True,
                "restaurants": fallback_restaurants,
                "source": "Google Gemini (Fallback — Estimated)",
                "last_updated": utc_now_iso(),
                "message": "OSM servers timed out or returned no matches; showing AI-assisted restaurant suggestions.",
            }

        return {
            "available": False,
            "restaurants": [],
            "source": osm_res.get("source", "OpenStreetMap (Free)"),
            "last_updated": utc_now_iso(),
            "message": osm_res.get("message", ""),
        }
