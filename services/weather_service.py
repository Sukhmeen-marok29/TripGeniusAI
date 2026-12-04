from datetime import date
from typing import Any
import requests
from config import AppConfig
from utils.helpers import TTLCache, make_cache_key, utc_now_iso

WEATHER_CODE_MAP: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow fall",
    73: "Moderate snow fall",
    75: "Heavy snow fall",
    80: "Rain showers",
    81: "Rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
}


class WeatherService:
    def __init__(self, config: AppConfig, cache: TTLCache) -> None:
        self.config = config
        self.cache = cache

    def geocode_city(self, city_name: str) -> dict[str, Any] | None:
        clean_name = city_name.strip()
        if not clean_name:
            return None

        key = make_cache_key("geocode", {"city": clean_name.lower()})
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        # 1. Try Open-Meteo Geocoding
        try:
            resp = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": clean_name, "count": 1, "language": "en", "format": "json"},
                timeout=10,
            )
            resp.raise_for_status()
            results = resp.json().get("results") or []
            if results:
                top = results[0]
                loc = {
                    "name": top.get("name", clean_name),
                    "country": top.get("country", ""),
                    "latitude": float(top["latitude"]),
                    "longitude": float(top["longitude"]),
                    "timezone": top.get("timezone", "auto"),
                    "geocode_source": "Open-Meteo Geocoding API",
                }
                self.cache.set(key, loc)
                return loc
        except requests.RequestException:
            pass

        # 2. Fallback to OpenStreetMap Nominatim (handles regions/states like "Himachal")
        try:
            nom_resp = requests.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": clean_name, "format": "json", "limit": 1},
                headers={"User-Agent": "TripGeniusAI/1.0 (student-travel-planner)"},
                timeout=10,
            )
            nom_resp.raise_for_status()
            nom_results = nom_resp.json() or []
            if nom_results:
                top = nom_results[0]
                loc = {
                    "name": top.get("display_name", clean_name).split(",")[0],
                    "country": "",
                    "latitude": float(top["lat"]),
                    "longitude": float(top["lon"]),
                    "timezone": "auto",
                    "geocode_source": "OpenStreetMap Nominatim (Free)",
                }
                self.cache.set(key, loc)
                return loc
        except requests.RequestException:
            pass

        return None

    def get_weather(
        self,
        destination: str,
        departure_date: date | None = None,
        return_date: date | None = None,
    ) -> dict[str, Any]:
        key = make_cache_key(
            "weather",
            {
                "dest": destination.strip().lower(),
                "dep": str(departure_date),
                "ret": str(return_date),
            },
        )
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        loc = self.geocode_city(destination)
        if not loc:
            return {
                "available": False,
                "location": None,
                "source": "Open-Meteo API",
                "last_updated": utc_now_iso(),
                "error": f"Could not geocode '{destination}'. Try a specific city/town name (e.g., Dharamshala, Manali, Shimla).",
                "daily_forecast": [],
                "suggestions": [],
            }

        try:
            resp = requests.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": loc["latitude"],
                    "longitude": loc["longitude"],
                    "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "timezone": loc.get("timezone", "auto"),
                    "forecast_days": 16,
                },
                timeout=12,
            )
            resp.raise_for_status()
            payload = resp.json()
        except requests.RequestException as exc:
            return {
                "available": True,
                "location": loc,
                "source": "Open-Meteo API",
                "last_updated": utc_now_iso(),
                "error": f"Open-Meteo forecast request failed ({exc}), but coordinates were resolved.",
                "daily_forecast": [],
                "suggestions": [],
            }

        current = payload.get("current") or {}
        daily = payload.get("daily") or {}
        dates = daily.get("time") or []
        tmaxs = daily.get("temperature_2m_max") or []
        tmins = daily.get("temperature_2m_min") or []
        rains = daily.get("precipitation_probability_max") or []
        codes = daily.get("weather_code") or []

        all_days: list[dict[str, Any]] = []
        for idx, d_str in enumerate(dates):
            code_val = int(codes[idx]) if idx < len(codes) and codes[idx] is not None else -1
            all_days.append(
                {
                    "date": d_str,
                    "condition": WEATHER_CODE_MAP.get(code_val, f"Code {code_val}"),
                    "temp_max_c": tmaxs[idx] if idx < len(tmaxs) else None,
                    "temp_min_c": tmins[idx] if idx < len(tmins) else None,
                    "rain_prob_pct": rains[idx] if idx < len(rains) else None,
                }
            )

        filtered_days = all_days
        horizon_note = ""
        if departure_date and return_date:
            dep_str = departure_date.isoformat()
            ret_str = return_date.isoformat()
            in_window = [d for d in all_days if dep_str <= d["date"] <= ret_str]
            if in_window:
                filtered_days = in_window
            else:
                horizon_note = (
                    f"Exact forecasts for {dep_str} to {ret_str} are outside the current forecast window; "
                    "showing closest available forecast days."
                )

        current_code = int(current.get("weather_code", -1))
        temp_c = current.get("temperature_2m")
        humidity = current.get("relative_humidity_2m")
        wind_kmh = current.get("wind_speed_10m")
        condition_str = WEATHER_CODE_MAP.get(current_code, f"Code {current_code}")

        suggestions: list[str] = []
        max_rain = max([d["rain_prob_pct"] or 0 for d in filtered_days] or [0])
        if max_rain >= 50 or "rain" in condition_str.lower() or "drizzle" in condition_str.lower():
            suggestions.append("Elevated rain probability: carry waterproof outerwear and keep indoor options ready.")
        if isinstance(temp_c, (int, float)) and temp_c <= 10:
            suggestions.append("Cool mountain weather: pack thermal layers and a windproof jacket.")
        elif isinstance(temp_c, (int, float)) and temp_c >= 32:
            suggestions.append("Warm weather: stay hydrated and plan outdoor walks in mornings/evenings.")
        if not suggestions:
            suggestions.append("Moderate conditions overall: verify daily weather close to departure.")

        result = {
            "available": True,
            "location": loc,
            "current": {
                "temperature_c": temp_c,
                "condition": condition_str,
                "rain_probability_pct": filtered_days[0]["rain_prob_pct"] if filtered_days else None,
                "humidity_pct": humidity,
                "wind_speed_kmh": wind_kmh,
            },
            "daily_forecast": filtered_days,
            "horizon_note": horizon_note,
            "suggestions": suggestions,
            "source": "Open-Meteo Forecast & Geocoding API",
            "last_updated": utc_now_iso(),
        }
        self.cache.set(key, result)
        return result