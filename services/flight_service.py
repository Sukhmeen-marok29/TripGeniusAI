from datetime import date
from typing import Any
from amadeus import Client as AmadeusClient, ResponseError
from config import AppConfig
from utils.helpers import TTLCache, convert_to_inr, make_cache_key, utc_now_iso


class FlightService:
    def __init__(self, config: AppConfig, cache: TTLCache) -> None:
        self.config = config
        self.cache = cache

    def search_flights(
        self,
        origin_iata: str,
        destination_iata: str,
        departure_date: date,
        return_date: date | None,
        adults: int,
    ) -> dict[str, Any]:
        origin = origin_iata.strip().upper()
        dest = destination_iata.strip().upper()
        key = make_cache_key(
            "flights",
            {
                "origin": origin,
                "dest": dest,
                "dep": str(departure_date),
                "ret": str(return_date),
                "adults": adults,
            },
        )
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        if not self.config.has_amadeus:
            return {
                "available": False,
                "flights": [],
                "source": "Amadeus Flight Offers API",
                "last_updated": utc_now_iso(),
                "message": (
                    "Amadeus API credentials are not configured. Set AMADEUS_CLIENT_ID and AMADEUS_CLIENT_SECRET in .env "
                    "and provide 3-letter IATA codes to query live flight schedules and fares."
                ),
            }

        if len(origin) != 3 or len(dest) != 3:
            return {
                "available": False,
                "flights": [],
                "source": "Amadeus Flight Offers API",
                "last_updated": utc_now_iso(),
                "message": "Provide valid 3-letter IATA airport/city codes (e.g., DEL, IXC, BLR, BOM) to search flights.",
            }

        try:
            amadeus = AmadeusClient(
                client_id=self.config.amadeus_client_id,
                client_secret=self.config.amadeus_client_secret,
                hostname=self.config.amadeus_hostname,
            )
            params: dict[str, Any] = {
                "originLocationCode": origin,
                "destinationLocationCode": dest,
                "departureDate": departure_date.isoformat(),
                "adults": max(1, adults),
                "max": 8,
            }
            if return_date and return_date >= departure_date:
                params["returnDate"] = return_date.isoformat()

            resp = amadeus.shopping.flight_offers_search.get(**params)
            dictionaries = (resp.result or {}).get("dictionaries") or {}
            carriers = dictionaries.get("carriers") or {}

            offers: list[dict[str, Any]] = []
            for offer in (resp.data or [])[:8]:
                price_obj = offer.get("price") or {}
                total_val = price_obj.get("total")
                curr = price_obj.get("currency", "INR")
                price_inr = convert_to_inr(float(total_val), curr) if total_val is not None else None

                itineraries = offer.get("itineraries") or []
                first_itin = itineraries[0] if itineraries else {}
                segments = first_itin.get("segments") or []
                first_seg = segments[0] if segments else {}
                last_seg = segments[-1] if segments else {}

                carrier_code = first_seg.get("carrierCode", "")
                operator_name = carriers.get(carrier_code, carrier_code or "Airline")

                offers.append(
                    {
                        "operator": operator_name,
                        "carrier_code": carrier_code,
                        "departure_at": ((first_seg.get("departure") or {}).get("at")) or "N/A",
                        "arrival_at": ((last_seg.get("arrival") or {}).get("at")) or "N/A",
                        "duration": first_itin.get("duration", "N/A"),
                        "stops": max(0, len(segments) - 1),
                        "price_inr": price_inr,
                        "price_verified": price_inr is not None,
                        "booking_url": "",
                        "source": "Amadeus Flight Offers API",
                    }
                )

            result = {
                "available": True,
                "flights": offers,
                "source": "Amadeus Flight Offers API",
                "last_updated": utc_now_iso(),
                "message": "" if offers else "No flight offers returned for these dates/codes.",
            }
            self.cache.set(key, result)
            return result
        except ResponseError as exc:
            return {
                "available": False,
                "flights": [],
                "source": "Amadeus Flight Offers API",
                "last_updated": utc_now_iso(),
                "message": f"Amadeus Flight API error: {exc}",
            }
        except Exception as exc:
            return {
                "available": False,
                "flights": [],
                "source": "Amadeus Flight Offers API",
                "last_updated": utc_now_iso(),
                "message": f"Flight search failed: {exc}",
            }