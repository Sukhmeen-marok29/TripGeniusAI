from typing import Any
import requests
from config import AppConfig
from utils.helpers import TTLCache, make_cache_key, utc_now_iso


class MapsService:
    def __init__(self, config: AppConfig, cache: TTLCache) -> None:
        self.config = config
        self.cache = cache

    def search_places(
        self,
        query: str,
        lat: float | None = None,
        lng: float | None = None,
        place_type: str | None = None,
        limit: int = 8,
    ) -> dict[str, Any]:
        if not self.config.has_google_maps:
            return {
                "available": False,
                "places": [],
                "source": "Google Maps Places API",
                "last_updated": utc_now_iso(),
                "message": "GOOGLE_MAPS_API_KEY is not configured. Add it to .env to fetch verified Google Places locations, ratings, and coordinates.",
            }

        key = make_cache_key(
            "places",
            {"q": query, "lat": lat, "lng": lng, "type": place_type, "limit": limit},
        )
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        params: dict[str, Any] = {
            "query": query,
            "key": self.config.google_maps_api_key,
        }
        if lat is not None and lng is not None:
            params["location"] = f"{lat},{lng}"
            params["radius"] = 8000
        if place_type:
            params["type"] = place_type

        try:
            resp = requests.get(
                "https://maps.googleapis.com/maps/api/place/textsearch/json",
                params=params,
                timeout=12,
            )
            resp.raise_for_status()
            data = resp.json()
            status = data.get("status")
            if status not in ("OK", "ZERO_RESULTS"):
                return {
                    "available": False,
                    "places": [],
                    "source": "Google Maps Places API",
                    "last_updated": utc_now_iso(),
                    "message": f"Google Places API returned status '{status}': {data.get('error_message', 'Check API enablement and billing.')}",
                }

            places: list[dict[str, Any]] = []
            for item in (data.get("results") or [])[:limit]:
                loc = (item.get("geometry") or {}).get("location") or {}
                place_id = item.get("place_id", "")
                maps_url = (
                    f"https://www.google.com/maps/place/?q=place_id:{place_id}"
                    if place_id
                    else ""
                )
                photo_url = ""
                photos = item.get("photos") or []
                if photos and photos[0].get("photo_reference"):
                    photo_url = (
                        "https://maps.googleapis.com/maps/api/place/photo"
                        f"?maxwidth=600&photo_reference={photos[0]['photo_reference']}&key={self.config.google_maps_api_key}"
                    )

                price_level = item.get("price_level")
                price_range_str = (
                    "₹" * max(1, int(price_level)) if isinstance(price_level, int) else "Not provided by API"
                )
                opening_hours = (item.get("opening_hours") or {}).get("open_now")
                hours_str = (
                    "Open now" if opening_hours is True else ("Closed now" if opening_hours is False else "Not provided by API")
                )

                places.append(
                    {
                        "name": item.get("name", "Unnamed Place"),
                        "address": item.get("formatted_address", "Address not provided"),
                        "lat": loc.get("lat"),
                        "lng": loc.get("lng"),
                        "rating": item.get("rating", "N/A"),
                        "user_ratings_total": item.get("user_ratings_total", 0),
                        "price_range": price_range_str,
                        "opening_hours": hours_str,
                        "types": item.get("types", []),
                        "photo_url": photo_url,
                        "maps_url": maps_url,
                        "source": "Google Maps Places API",
                    }
                )

            result = {
                "available": True,
                "places": places,
                "source": "Google Maps Places API",
                "last_updated": utc_now_iso(),
                "message": "",
            }
            self.cache.set(key, result)
            return result
        except requests.RequestException as exc:
            return {
                "available": False,
                "places": [],
                "source": "Google Maps Places API",
                "last_updated": utc_now_iso(),
                "message": f"Google Places request failed: {exc}",
            }

    def get_distance_matrix(
        self,
        origins: list[str],
        destinations: list[str],
        mode: str = "driving",
    ) -> dict[str, Any]:
        if not self.config.has_google_maps:
            return {
                "available": False,
                "rows": [],
                "source": "Google Maps Distance Matrix API",
                "last_updated": utc_now_iso(),
                "message": "GOOGLE_MAPS_API_KEY not configured.",
            }
        try:
            resp = requests.get(
                "https://maps.googleapis.com/maps/api/distancematrix/json",
                params={
                    "origins": "|".join(origins),
                    "destinations": "|".join(destinations),
                    "mode": mode,
                    "key": self.config.google_maps_api_key,
                },
                timeout=12,
            )
            resp.raise_for_status()
            data = resp.json()
            return {
                "available": data.get("status") == "OK",
                "rows": data.get("rows") or [],
                "status": data.get("status"),
                "source": "Google Maps Distance Matrix API",
                "last_updated": utc_now_iso(),
            }
        except requests.RequestException as exc:
            return {
                "available": False,
                "rows": [],
                "source": "Google Maps Distance Matrix API",
                "last_updated": utc_now_iso(),
                "error": str(exc),
            }