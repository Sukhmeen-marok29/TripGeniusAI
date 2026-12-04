import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Any

from config import CURRENCY_RATES_FROM_INR, CURRENCY_SYMBOLS


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def convert_from_inr(amount_inr: float, target_currency: str) -> float:
    rate = CURRENCY_RATES_FROM_INR.get(target_currency, 1.0)
    return round(amount_inr * rate, 2)


def convert_to_inr(amount: float, source_currency: str) -> float:
    rate = CURRENCY_RATES_FROM_INR.get(source_currency, 1.0)
    if rate <= 0:
        return amount
    return round(amount / rate, 2)


def format_currency(amount_inr: float, currency: str = "INR") -> str:
    symbol = CURRENCY_SYMBOLS.get(currency, "₹")
    converted = convert_from_inr(amount_inr, currency)
    if currency == "INR":
        return f"{symbol}{converted:,.0f}"
    return f"{symbol}{converted:,.2f}"


def make_cache_key(namespace: str, payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"{namespace}:{digest}"


class TTLCache:
    def __init__(self, default_ttl: int = 900) -> None:
        self.default_ttl = default_ttl
        self._store: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        entry = self._store.get(key)
        if not entry:
            return None
        expires_at, value = entry
        if time.time() > expires_at:
            self._store.pop(key, None)
            return None
        return value

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        effective_ttl = self.default_ttl if ttl is None else ttl
        self._store[key] = (time.time() + effective_ttl, value)