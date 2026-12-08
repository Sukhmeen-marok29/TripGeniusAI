import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

CURRENCY_RATES_FROM_INR: dict[str, float] = {
    "INR": 1.0,
    "USD": 0.0118,
    "EUR": 0.0109,
    "GBP": 0.0091,
    "AED": 0.0434,
}

CURRENCY_SYMBOLS: dict[str, str] = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "AED": "AED ",
}

TRAVEL_TYPES = ["Solo", "Couple", "Family", "Friends", "Business"]

TRAVEL_PREFERENCES = [
    "Adventure",
    "Nature",
    "Historical places",
    "Beaches",
    "Shopping",
    "Spiritual tourism",
    "Food exploration",
    "Luxury",
    "Budget travel",
]

ACCOMMODATION_TYPES = [
    "Budget hotel",
    "Standard hotel",
    "Premium hotel",
    "Luxury hotel",
    "Hostel",
    "Homestay",
]

TRANSPORT_PREFERENCES = [
    "Flight",
    "Train",
    "Bus",
    "Rental car",
    "Local taxi",
    "Public transportation",
    "Flexible / Mixed",
]

FOOD_PREFERENCES = [
    "No restriction",
    "Vegetarian",
    "Vegan",
    "Non-vegetarian",
    "Jain / Satvik",
]

BUDGET_CATEGORIES = [
    "Transportation",
    "Accommodation",
    "Food",
    "Sightseeing",
    "Activities",
    "Local transportation",
    "Shopping",
    "Emergency expenses",
]


@dataclass(frozen=True)
class AppConfig:
    gemini_api_key: str
    gemini_model: str
    gemini_fallback_models: tuple[str, ...]
    amadeus_client_id: str
    amadeus_client_secret: str
    amadeus_hostname: str
    google_maps_api_key: str
    mongodb_uri: str
    mongodb_db_name: str
    cache_ttl_seconds: int

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key.strip())

    @property
    def has_amadeus(self) -> bool:
        return bool(self.amadeus_client_id.strip() and self.amadeus_client_secret.strip())

    @property
    def has_google_maps(self) -> bool:
        return bool(self.google_maps_api_key.strip())

    @property
    def has_mongodb(self) -> bool:
        return bool(self.mongodb_uri.strip())


def get_config() -> AppConfig:
    primary = (os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()
    fallbacks_raw = (
        os.getenv("GEMINI_FALLBACK_MODELS")
        or "gemini-4-hydrogen,gemini-3.8-flash-lite"
    )
    fallbacks = tuple(
        m.strip() for m in fallbacks_raw.split(",") if m.strip()
    )
    return AppConfig(
        gemini_api_key=(os.getenv("GEMINI_API_KEY") or "").strip(),
        gemini_model=primary,
        gemini_fallback_models=fallbacks,
        amadeus_client_id=(os.getenv("AMADEUS_CLIENT_ID") or "").strip(),
        amadeus_client_secret=(os.getenv("AMADEUS_CLIENT_SECRET") or "").strip(),
        amadeus_hostname=(os.getenv("AMADEUS_HOSTNAME") or "test").strip() or "test",
        google_maps_api_key=(os.getenv("GOOGLE_MAPS_API_KEY") or "").strip(),
        mongodb_uri=(os.getenv("MONGODB_URI") or "").strip(),
        mongodb_db_name=(os.getenv("MONGODB_DB_NAME") or "tripgenius_ai").strip() or "tripgenius_ai",
        cache_ttl_seconds=int((os.getenv("CACHE_TTL_SECONDS") or "900").strip() or "900"),
    )