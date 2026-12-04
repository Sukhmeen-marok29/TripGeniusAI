from typing import Any
from config import AppConfig
from services.maps_service import MapsService
from services.osm_service import OSMPlacesService
from utils.helpers import utc_now_iso


class RestaurantService:
    def __init__(self, config: AppConfig, maps_service: MapsService) -> None:
        self.config = config
        self.maps_service = maps_service
        self.osm_service = OSMPlacesService(maps_service.cache)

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

        return {
            "available": osm_res.get("available", False),
            "restaurants": restaurants,
            "source": osm_res.get("source", "OpenStreetMap (Free)"),
            "last_updated": utc_now_iso(),
            "message": osm_res.get("message", ""),
        }