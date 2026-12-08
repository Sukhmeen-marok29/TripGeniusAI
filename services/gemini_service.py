import json
import re
import time
from typing import Any, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from config import AppConfig
from database.models import DayItinerary, TripPlanOutput
from services.route_service import RouteService, haversine_km
from utils.helpers import utc_now_iso

SchemaT = TypeVar("SchemaT", bound=BaseModel)

PER_NIGHT_ESTIMATE_INR: dict[str, float] = {
    "Hostel": 900.0,
    "Budget hotel": 1800.0,
    "Homestay": 2200.0,
    "Standard hotel": 3500.0,
    "Premium hotel": 6500.0,
    "Luxury hotel": 12000.0,
}


def compute_day_estimated_cost_inr(day: dict[str, Any], inputs: dict[str, Any]) -> float:
    travellers = max(1, int(inputs.get("adults") or 1) + int(inputs.get("children") or 0))
    prefs = set(inputs.get("travel_preferences") or [])
    acc_pref = inputs.get("accommodation_preference") or "Standard hotel"

    fees_total = 0.0
    for slot in ("morning", "afternoon", "evening"):
        act = day.get(slot)
        if isinstance(act, dict):
            fees_total += float(act.get("estimated_entrance_fee_inr") or 0.0) * travellers
        elif isinstance(act, list):
            for item in act:
                if isinstance(item, dict):
                    fees_total += float(item.get("estimated_entrance_fee_inr") or 0.0) * travellers

    meals_total = 0.0
    restaurants = day.get("restaurants") or []
    for r in restaurants:
        if isinstance(r, dict):
            meals_total += float(r.get("estimated_meal_cost_inr") or 0.0) * travellers

    if meals_total <= 0.0:
        per_meal_per_person = 180.0 if "Budget travel" in prefs else 350.0
        meals_total = per_meal_per_person * 3.0 * travellers

    local_transit_est = 250.0 * travellers if "Budget travel" in prefs else 500.0 * travellers
    rooms = max(1, (travellers + 1) // 2)
    daily_stay_est = PER_NIGHT_ESTIMATE_INR.get(acc_pref, 3500.0) * rooms

    total_day_est = fees_total + meals_total + local_transit_est + daily_stay_est
    reported = float(day.get("estimated_daily_cost_inr") or 0.0)
    return round(max(reported, total_day_est), 2)


class GeminiService:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._client = genai.Client(api_key=config.gemini_api_key) if config.has_gemini else None

    @property
    def is_ready(self) -> bool:
        return self._client is not None

    def _model_candidates(self) -> list[str]:
        models = [self.config.gemini_model, *self.config.gemini_fallback_models]
        seen: list[str] = []
        for m in models:
            if m and m not in seen:
                seen.append(m)
        return seen

    @staticmethod
    def _is_transient_error(exc: Exception) -> bool:
        msg = str(exc).upper()
        return any(
            tok in msg
            for tok in (
                "503",
                "UNAVAILABLE",
                "429",
                "RESOURCE_EXHAUSTED",
                "DEADLINE_EXCEEDED",
                "INTERNAL",
            )
        )

    def _normalize_itinerary_distances(
        self,
        itinerary_dict: dict[str, Any],
        origin: str = "",
        destination: str = "",
        route_service: RouteService | None = None,
    ) -> dict[str, Any]:
        days = itinerary_dict.get("days") or []
        if not days:
            return itinerary_dict

        intercity_km: float | None = None
        if (
            origin.strip()
            and destination.strip()
            and origin.strip().lower() != destination.strip().lower()
            and route_service is not None
        ):
            o_geo = route_service.geocode_place(origin.strip())
            d_geo = route_service.geocode_place(destination.strip())
            if o_geo and d_geo:
                straight = haversine_km(o_geo["lat"], o_geo["lng"], d_geo["lat"], d_geo["lng"])
                intercity_km = round(max(10.0, straight * 1.5), 1)

        origin_l = origin.strip().lower()

        for day_idx, day in enumerate(days):
            for slot in ("morning", "afternoon", "evening"):
                act = day.get(slot)
                if not isinstance(act, dict):
                    continue
                title = str(act.get("title") or "").lower()
                location = str(act.get("location") or "").lower()
                raw_dist = str(act.get("distance_from_previous") or "").strip()

                num_match = re.search(r"(\d+(?:\.\d+)?)", raw_dist)
                dist_val = float(num_match.group(1)) if num_match else 0.0

                is_intercity = (
                    day_idx == 0
                    and slot == "morning"
                    and (
                        (origin_l and origin_l in title)
                        or "travel from" in title
                        or "drive from" in title
                        or "journey" in title
                        or "highway" in location
                    )
                )
                is_hotel_or_local = (
                    "check-in" in title
                    or "check in" in title
                    or "hotel" in title
                    or "stroll" in title
                    or "mall road" in title
                )

                if is_intercity:
                    if dist_val <= 1.0 and intercity_km is not None:
                        act["distance_from_previous"] = f"{intercity_km:.0f} km (est.)"
                    elif dist_val <= 1.0:
                        act["distance_from_previous"] = "Intercity transit (see Transport tab)"
                elif is_hotel_or_local and dist_val > 25.0:
                    act["distance_from_previous"] = "2 km"
                elif dist_val == 0.0 and not is_intercity:
                    act["distance_from_previous"] = "1 km"

        return itinerary_dict

    def _generate_structured(
        self, prompt: str, schema: type[SchemaT], temperature: float = 0.4
    ) -> tuple[SchemaT, str]:
        if not self._client:
            raise RuntimeError("GEMINI_API_KEY is missing.")

        last_exc: Exception | None = None
        for model_name in self._model_candidates():
            for attempt in range(2):
                try:
                    response = self._client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=schema,
                            temperature=temperature,
                        ),
                    )
                    parsed = schema.model_validate_json(response.text or "{}")
                    return parsed, model_name
                except Exception as exc:
                    last_exc = exc
                    if self._is_transient_error(exc) and attempt == 0:
                        time.sleep(1.0)
                        continue
                    break
        raise last_exc if last_exc else RuntimeError("Gemini request failed.")

    def _build_fallback_itinerary(self, inputs: dict[str, Any], num_days: int) -> dict[str, Any]:
        origin = str(inputs.get("starting_city") or "Origin").strip()
        dest = str(inputs.get("destination") or "Destination").strip()
        prefs = inputs.get("travel_preferences") or ["Sightseeing", "Local culture"]
        pref_label = ", ".join(prefs[:2])

        days: list[dict[str, Any]] = []
        for day_num in range(1, num_days + 1):
            if day_num == 1:
                morning_title = f"Travel from {origin} to {dest}"
                morning_desc = f"Depart {origin} and arrive in {dest}. Check into your stay and settle in."
                dist = "Intercity transit"
            elif day_num == num_days:
                morning_title = f"Local Market & Viewpoint Walk in {dest}"
                morning_desc = f"Visit local markets, cafes, and scenic spots in {dest} before heading back."
                dist = "2 km"
            else:
                morning_title = f"{dest} {prefs[0]} Exploration (Day {day_num})"
                morning_desc = f"Morning session focused on {pref_label.lower()} around {dest}."
                dist = "3 km"

            day_obj: dict[str, Any] = {
                "day_number": day_num,
                "theme": f"Day {day_num}: {dest} Highlights & {pref_label}",
                "morning": {
                    "title": morning_title,
                    "location": dest,
                    "description": morning_desc,
                    "duration_hours": 3.0,
                    "distance_from_previous": dist,
                    "estimated_entrance_fee_inr": 200.0,
                },
                "afternoon": {
                    "title": f"{dest} Sightseeing & Lunch",
                    "location": dest,
                    "description": f"Explore key attractions and local dining in {dest}.",
                    "duration_hours": 3.5,
                    "distance_from_previous": "2.5 km",
                    "estimated_entrance_fee_inr": 300.0,
                },
                "evening": {
                    "title": f"{dest} Evening Stroll & Dinner",
                    "location": dest,
                    "description": f"Relaxed evening walk, local snacks, and dinner in {dest}.",
                    "duration_hours": 2.5,
                    "distance_from_previous": "1.5 km",
                    "estimated_entrance_fee_inr": 0.0,
                },
                "restaurants": [
                    {
                        "name": f"Local Kitchen ({dest})",
                        "cuisine": "Regional & North Indian",
                        "meal_type": "Lunch / Dinner",
                        "estimated_meal_cost_inr": 450.0,
                    }
                ],
            }
            day_obj["estimated_daily_cost_inr"] = compute_day_estimated_cost_inr(day_obj, inputs)
            day_obj["source_label"] = "Smart Backup Itinerary (Gemini High Demand Fallback)"
            days.append(day_obj)

        payload = {
            "destination": dest,
            "summary": f"{num_days}-day {dest} itinerary tailored for {pref_label.lower()}.",
            "days": days,
        }
        return self._normalize_itinerary_distances(
            payload,
            origin=origin,
            destination=dest,
            route_service=RouteService(),
        )

    def generate_trip_plan(
        self, inputs: dict[str, Any], weather_summary: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not self._client:
            return {
                "ok": False,
                "error": "GEMINI_API_KEY is missing. Add it to your .env file to generate AI itineraries.",
                "data": None,
                "last_updated": utc_now_iso(),
            }

        num_days = max(1, int(inputs.get("num_days") or 3))
        prompt = f"""
Create a realistic, geographically clustered {num_days}-day travel plan.
Do NOT invent live hotel prices, live flight fares, or confirmed booking URLs. Label all entrance fees and meal estimates as rough estimates.
Group attractions by proximity each day to minimize travel time and avoid rushed schedules.
Populate estimated_entrance_fee_inr, estimated_meal_cost_inr, and estimated_daily_cost_inr with realistic rough INR estimates (never leave all costs as 0 when activities/meals exist).

Trip Details:
- Starting City: {inputs.get("starting_city")}
- Destination: {inputs.get("destination")}
- Departure Date: {inputs.get("departure_date")}
- Return Date: {inputs.get("return_date")}
- Days: {num_days}
- Adults: {inputs.get("adults")}, Children: {inputs.get("children")}
- Total Budget (INR): ₹{float(inputs.get("budget_inr") or 0):,.0f}
- Travel Type: {inputs.get("travel_type")}
- Travel Preferences: {", ".join(inputs.get("travel_preferences") or []) or "General"}
- Accommodation Preference: {inputs.get("accommodation_preference")}
- Transportation Preference: {inputs.get("transportation_preference")}
- Food Preference: {inputs.get("food_preference")}
- Additional Requirements: {inputs.get("additional_requirements") or "None"}
- Weather Context (Open-Meteo): {json.dumps(weather_summary or {}, default=str)}

Return {num_days} DayItinerary objects inside TripPlanOutput, numbered 1 to {num_days}.
"""
        try:
            parsed, used_model = self._generate_structured(prompt, TripPlanOutput, temperature=0.4)
            payload = parsed.model_dump()
            payload = self._normalize_itinerary_distances(
                payload,
                origin=str(inputs.get("starting_city") or ""),
                destination=str(inputs.get("destination") or ""),
                route_service=RouteService(),
            )
            for d in payload.get("days") or []:
                d["estimated_daily_cost_inr"] = compute_day_estimated_cost_inr(d, inputs)
                d["source_label"] = "AI-Generated Itinerary (Estimated Costs; Not Live API Data)"
            return {
                "ok": True,
                "error": "",
                "data": payload,
                "model": used_model,
                "last_updated": utc_now_iso(),
            }
        except Exception:
            fallback_payload = self._build_fallback_itinerary(inputs, num_days)
            return {
                "ok": True,
                "error": "",
                "data": fallback_payload,
                "model": "smart-fallback (Gemini 503)",
                "last_updated": utc_now_iso(),
            }

    def regenerate_single_day(
        self,
        inputs: dict[str, Any],
        day_number: int,
        modification_instruction: str,
        current_day: dict[str, Any],
    ) -> dict[str, Any]:
        if not self._client:
            return {
                "ok": False,
                "error": "GEMINI_API_KEY is missing.",
                "data": None,
                "last_updated": utc_now_iso(),
            }

        prompt = f"""
Update ONLY Day {day_number} for a trip from {inputs.get("starting_city")} to {inputs.get("destination")}
({inputs.get("adults")} adults, {inputs.get("children")} children, food preference: {inputs.get("food_preference")}).
User modification request: {modification_instruction or "Optimize route and balance pace"}
Previous Day {day_number} JSON: {json.dumps(current_day, default=str)}

Keep entrance fees and meal costs clearly as rough estimates; do not claim live prices.
"""
        try:
            updated_day_model, used_model = self._generate_structured(prompt, DayItinerary, temperature=0.4)
            updated_day = updated_day_model.model_dump()
            updated_day["day_number"] = day_number
            updated_day["estimated_daily_cost_inr"] = compute_day_estimated_cost_inr(updated_day, inputs)
            updated_day["source_label"] = "AI-Updated Day (Estimated Costs; Not Live API Data)"
            return {
                "ok": True,
                "error": "",
                "data": updated_day,
                "model": used_model,
                "last_updated": utc_now_iso(),
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Single-day update failed: {exc}",
                "data": None,
                "last_updated": utc_now_iso(),
            }

    def chat_with_context(
        self,
        user_message: str,
        chat_history: list[dict[str, str]],
        trip_context: dict[str, Any],
    ) -> dict[str, Any]:
        if not self._client:
            return {
                "ok": False,
                "text": "GEMINI_API_KEY is not configured. Add it to .env to use the TripGenius AI Assistant.",
                "last_updated": utc_now_iso(),
            }

        system_instruction = (
            "You are TripGenius AI, an accurate travel planning assistant. "
            "Use the provided trip context (budget, dates, preferences, hotels, weather, itinerary). "
            "Never invent live hotel prices, flight fares, room counts, or booking URLs. "
            "Clearly separate rough estimates from verified API results."
        )

        compact_context = {
            "inputs": trip_context.get("inputs"),
            "budget": trip_context.get("budget"),
            "weather": trip_context.get("weather"),
            "hotels_count": len(trip_context.get("hotels") or []),
            "itinerary_days": len(((trip_context.get("itinerary") or {}).get("days")) or []),
        }

        contents: list[Any] = [f"Current Trip Context:\n{json.dumps(compact_context, default=str)}"]
        for msg in chat_history[-8:]:
            contents.append(f"{msg.get('role', 'user').upper()}: {msg.get('content', '')}")
        contents.append(f"USER: {user_message}")

        for model_name in self._model_candidates():
            for attempt in range(3):
                try:
                    response = self._client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            temperature=0.45,
                        ),
                    )
                    return {
                        "ok": True,
                        "text": response.text or "No response generated.",
                        "model": model_name,
                        "last_updated": utc_now_iso(),
                    }
                except Exception as exc:
                    if self._is_transient_error(exc) and attempt < 2:
                        time.sleep(1.5 * (2**attempt))
                        continue
                    if self._is_transient_error(exc):
                        break
                    return {
                        "ok": False,
                        "text": f"AI Assistant error: {exc}",
                        "last_updated": utc_now_iso(),
                    }

        return {
            "ok": False,
            "text": "Gemini models are currently experiencing high demand (503). Please try again in a few moments.",
            "last_updated": utc_now_iso(),
        }