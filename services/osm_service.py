from typing import Any
import requests
from utils.helpers import TTLCache, make_cache_key, utc_now_iso


class OSMPlacesService:
    NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
    OVERPASS_URLS = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
    ]

    def __init__(self, cache: TTLCache) -> None:
        self.cache = cache

    def search_by_destination(
        self,
        destination: str,
        category: str,
        lat: float | None = None,
        lng: float | None = None,
        dietary_filter: str = "No restriction",
        limit: int = 10,
    ) -> dict[str, Any]:
        clean_dest = (destination or "").strip()
        key = make_cache_key(
            "osm_dest",
            {
                "dest": clean_dest.lower(),
                "cat": category,
                "diet": dietary_filter,
                "limit": limit,
                "lat": round(float(lat), 3) if lat is not None else None,
                "lng": round(float(lng), 3) if lng is not None else None,
            },
        )
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        headers = {
            "User-Agent": "TripGeniusAI/1.0 (BTech-Project; local-app)",
            "Accept": "application/json",
        }

        if category == "hotel":
            query_text = f"hotels in {clean_dest}"
        elif category == "restaurant":
            query_text = f"restaurants in {clean_dest}"
        else:
            query_text = f"tourist attractions in {clean_dest}"

        items: list[dict[str, Any]] = []
        seen: set[str] = set()

        try:
            params: dict[str, Any] = {
                "q": query_text,
                "format": "json",
                "addressdetails": 1,
                "limit": min(25, limit * 2),
            }
            if lat is not None and lng is not None:
                delta = 0.08
                params["viewbox"] = f"{float(lng) - delta},{float(lat) + delta},{float(lng) + delta},{float(lat) - delta}"
                params["bounded"] = 0

            resp = requests.get(
                self.NOMINATIM_URL,
                params=params,
                headers=headers,
                timeout=12,
            )
            resp.raise_for_status()
            for row in resp.json() or []:
                display = (row.get("display_name") or "").strip()
                name = (row.get("name") or (display.split(",")[0] if display else "")).strip()
                if not name or name.lower() in seen:
                    continue
                seen.add(name.lower())

                p_lat = float(row["lat"]) if row.get("lat") is not None else None
                p_lng = float(row["lon"]) if row.get("lon") is not None else None
                osm_map_url = (
                    f"https://www.openstreetmap.org/?mlat={p_lat}&mlon={p_lng}#map=17/{p_lat}/{p_lng}"
                    if p_lat is not None and p_lng is not None
                    else ""
                )
                addr_obj = row.get("address") or {}
                short_addr = ", ".join(
                    [
                        part
                        for part in [
                            addr_obj.get("road"),
                            addr_obj.get("suburb") or addr_obj.get("neighbourhood"),
                            addr_obj.get("city") or addr_obj.get("town") or clean_dest,
                        ]
                        if part
                    ]
                ) or display

                items.append(
                    {
                        "name": name,
                        "address": short_addr,
                        "lat": p_lat,
                        "lng": p_lng,
                        "cuisine": row.get("type", category.title()).replace("_", " ").title(),
                        "diet_veg": "Not listed",
                        "diet_vegan": "Not listed",
                        "opening_hours": "Not listed on OSM search",
                        "website": osm_map_url,
                        "maps_url": osm_map_url,
                        "source": "OpenStreetMap Nominatim (Free)",
                    }
                )
                if len(items) >= limit:
                    break
        except requests.RequestException:
            pass

        if items:
            result = {
                "available": True,
                "items": items,
                "source": "OpenStreetMap Nominatim (Free)",
                "last_updated": utc_now_iso(),
                "message": "",
            }
            self.cache.set(key, result)
            return result

        if lat is not None and lng is not None:
            tag_filter = {
                "hotel": 'nwr["tourism"~"hotel|hostel|guest_house|resort"]',
                "restaurant": 'nwr["amenity"~"restaurant|cafe|fast_food"]',
                "attraction": 'nwr["tourism"~"attraction|museum|viewpoint|monument|theme_park"]',
            }.get(category, 'nwr["tourism"="attraction"]')
            overpass_q = f'[out:json][timeout:10];({tag_filter}(around:5000,{lat},{lng}););out center {limit * 2};'

            for url in self.OVERPASS_URLS:
                try:
                    op_resp = requests.post(
                        url,
                        data={"data": overpass_q},
                        headers={**headers, "Accept": "application/json, */*"},
                        timeout=12,
                    )
                    op_resp.raise_for_status()
                    for el in op_resp.json().get("elements") or []:
                        tags = el.get("tags") or {}
                        name = (tags.get("name") or "").strip()
                        if not name or name.lower() in seen:
                            continue
                        seen.add(name.lower())
                        center = el.get("center") or {}
                        p_lat = el.get("lat") if el.get("lat") is not None else center.get("lat")
                        p_lng = el.get("lon") if el.get("lon") is not None else center.get("lon")
                        osm_map_url = (
                            f"https://www.openstreetmap.org/?mlat={p_lat}&mlon={p_lng}#map=17/{p_lat}/{p_lng}"
                            if p_lat is not None and p_lng is not None
                            else ""
                        )
                        items.append(
                            {
                                "name": name,
                                "address": clean_dest,
                                "lat": p_lat,
                                "lng": p_lng,
                                "cuisine": tags.get("cuisine", "Not listed on OSM"),
                                "diet_veg": tags.get("diet:vegetarian", "Not listed"),
                                "diet_vegan": tags.get("diet:vegan", "Not listed"),
                                "opening_hours": tags.get("opening_hours", "Not listed on OSM"),
                                "website": tags.get("website") or osm_map_url,
                                "maps_url": osm_map_url,
                                "source": "OpenStreetMap Overpass API (Free)",
                            }
                        )
                        if len(items) >= limit:
                            break
                    if items:
                        result = {
                            "available": True,
                            "items": items,
                            "source": "OpenStreetMap Overpass API (Free)",
                            "last_updated": utc_now_iso(),
                            "message": "",
                        }
                        self.cache.set(key, result)
                        return result
                except requests.RequestException:
                    continue

        return {
            "available": False,
            "items": [],
            "source": "OpenStreetMap (Free)",
            "last_updated": utc_now_iso(),
            "message": f"Could not load {category}s for '{clean_dest}' right now (external OSM servers timed out or returned no matches).",
        }