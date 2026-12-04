from datetime import date
from typing import Any
from amadeus import Client as AmadeusClient, ResponseError
from config import AppConfig
from services.maps_service import MapsService
from services.osm_service import OSMPlacesService
from utils.helpers import TTLCache, convert_to_inr, make_cache_key, utc_now_iso


class HotelService:
    def __init__(self, config: AppConfig, cache: TTLCache, maps_service: MapsService) -> None:
        self.config = config
        self.cache = cache
        self.maps_service = maps_service
        self.osm_service = OSMPlacesService(cache)

    def search_hotels(
        self,
        destination: str,
        check_in: date,
        check_out: date,
        adults: int,
        city_iata: str = "",
        lat: float | None = None,
        lng: float | None = None,
    ) -> dict[str, Any]:
        nights = max(1, (check_out - check_in).days)
        key = make_cache_key(
            "hotels",
            {
                "dest": destination.strip().lower(),
                "in": str(check_in),
                "out": str(check_out),
                "adults": adults,
                "iata": city_iata.strip().upper(),
            },
        )
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        hotels: list[dict[str, Any]] = []
        sources_used: list[str] = []
        messages: list[str] = []

        if self.config.has_amadeus and city_iata.strip():
            try:
                amadeus = AmadeusClient(
                    client_id=self.config.amadeus_client_id,
                    client_secret=self.config.amadeus_client_secret,
                    hostname=self.config.amadeus_hostname,
                )
                hotel_list_resp = amadeus.reference_data.locations.hotels.by_city.get(
                    cityCode=city_iata.strip().upper()
                )
                hotel_entries = (hotel_list_resp.data or [])[:15]
                hotel_ids = [h.get("hotelId") for h in hotel_entries if h.get("hotelId")]

                offers_by_hotel_id: dict[str, dict[str, Any]] = {}
                if hotel_ids:
                    offers_resp = amadeus.shopping.hotel_offers_search.get(
                        hotelIds=",".join(hotel_ids[:10]),
                        adults=str(max(1, adults)),
                        checkInDate=check_in.isoformat(),
                        checkOutDate=check_out.isoformat(),
                    )
                    for item in offers_resp.data or []:
                        hid = (item.get("hotel") or {}).get("hotelId")
                        offers = item.get("offers") or []
                        if hid and offers:
                            offers_by_hotel_id[hid] = offers[0]

                for h in hotel_entries[:8]:
                    hid = h.get("hotelId", "")
                    offer = offers_by_hotel_id.get(hid)
                    price_total_inr: float | None = None
                    price_per_night_inr: float | None = None
                    room_info = "Not provided by API"
                    cancel_policy = "Not provided by API"
                    price_verified = False

                    if offer:
                        price_obj = offer.get("price") or {}
                        raw_total = price_obj.get("total")
                        curr = price_obj.get("currency", "INR")
                        if raw_total is not None:
                            price_total_inr = convert_to_inr(float(raw_total), curr)
                            price_per_night_inr = round(price_total_inr / nights, 2)
                            price_verified = True
                        room_desc = ((offer.get("room") or {}).get("description") or {}).get("text")
                        room_type_est = ((offer.get("room") or {}).get("typeEstimated") or {}).get("category")
                        room_info = room_desc or room_type_est or "Available offer"
                        cancel_info = (offer.get("policies") or {}).get("cancellation") or {}
                        if cancel_info.get("deadline"):
                            cancel_policy = f"Free cancellation until {cancel_info['deadline']}"
                        elif cancel_info.get("type"):
                            cancel_policy = str(cancel_info["type"])

                    geo = h.get("geoCode") or {}
                    hotels.append(
                        {
                            "name": h.get("name", "Unnamed Hotel"),
                            "address": ((h.get("address") or {}).get("lines") or [destination])[0],
                            "lat": geo.get("latitude"),
                            "lng": geo.get("longitude"),
                            "price_per_night_inr": price_per_night_inr,
                            "total_accommodation_inr": price_total_inr,
                            "price_verified": price_verified,
                            "rating": None,
                            "review_count": None,
                            "room_availability": room_info,
                            "photo_url": "",
                            "facilities": ["Not provided by API"],
                            "check_in_out": "Not provided by API",
                            "cancellation_policy": cancel_policy,
                            "distance_from_attractions": "See Interactive Map",
                            "booking_url": "",
                            "source": "Amadeus Hotel API",
                        }
                    )
                if hotels:
                    sources_used.append("Amadeus Hotel API")
            except (ResponseError, Exception) as exc:
                messages.append(f"Amadeus Hotel API notice: {exc}")

        if len(hotels) < 5 and self.config.has_google_maps:
            places_res = self.maps_service.search_places(
                query=f"hotels in {destination}",
                lat=lat,
                lng=lng,
                place_type="lodging",
                limit=8,
            )
            if places_res.get("available"):
                existing = {x["name"].lower() for x in hotels}
                for p in places_res.get("places") or []:
                    if p["name"].lower() in existing:
                        continue
                    hotels.append(
                        {
                            "name": p["name"],
                            "address": p["address"],
                            "lat": p["lat"],
                            "lng": p["lng"],
                            "price_per_night_inr": None,
                            "total_accommodation_inr": None,
                            "price_verified": False,
                            "rating": p.get("rating"),
                            "review_count": p.get("user_ratings_total"),
                            "room_availability": "Live room count not provided by Places API",
                            "photo_url": p.get("photo_url", ""),
                            "facilities": ["Not provided by Places API"],
                            "check_in_out": "Not provided by Places API",
                            "cancellation_policy": "Check booking partner",
                            "distance_from_attractions": "See Interactive Map",
                            "booking_url": p.get("maps_url", ""),
                            "source": "Google Maps Places API",
                        }
                    )
                    if len(hotels) >= 8:
                        break
                if places_res.get("places"):
                    sources_used.append("Google Maps Places API")

        if len(hotels) < 5:
            osm_res = self.osm_service.search_by_destination(
                destination=destination,
                category="hotel",
                lat=lat,
                lng=lng,
                limit=8,
            )
            if osm_res.get("available"):
                existing = {x["name"].lower() for x in hotels}
                for item in osm_res.get("items") or []:
                    if item["name"].lower() in existing:
                        continue
                    hotels.append(
                        {
                            "name": item["name"],
                            "address": item["address"],
                            "lat": item["lat"],
                            "lng": item["lng"],
                            "price_per_night_inr": None,
                            "total_accommodation_inr": None,
                            "price_verified": False,
                            "rating": None,
                            "review_count": None,
                            "room_availability": "Live room rates not provided by OpenStreetMap",
                            "photo_url": "",
                            "facilities": ["Listed on OpenStreetMap"],
                            "check_in_out": "Not listed on OSM",
                            "cancellation_policy": "Check property directly",
                            "distance_from_attractions": "See Interactive Map",
                            "booking_url": item.get("website") or item.get("maps_url") or "",
                            "source": item.get("source", "OpenStreetMap (Free)"),
                        }
                    )
                    if len(hotels) >= 8:
                        break
                if osm_res.get("items"):
                    sources_used.append(osm_res.get("source", "OpenStreetMap (Free)"))
            elif osm_res.get("message"):
                messages.append(osm_res["message"])

        result = {
            "hotels": hotels,
            "nights": nights,
            "sources": sources_used,
            "messages": messages,
            "last_updated": utc_now_iso(),
        }
        self.cache.set(key, result)
        return result