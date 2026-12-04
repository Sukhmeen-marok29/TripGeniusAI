from typing import Any
from config import BUDGET_CATEGORIES
from database.models import BudgetBreakdown
from utils.helpers import utc_now_iso

DEFAULT_SHARES: dict[str, float] = {
    "Transportation": 0.16,
    "Accommodation": 0.28,
    "Food": 0.16,
    "Sightseeing": 0.10,
    "Activities": 0.10,
    "Local transportation": 0.08,
    "Shopping": 0.07,
    "Emergency expenses": 0.05,
}


def compute_budget_breakdown(
    total_budget_inr: float,
    days: int,
    travellers: int,
    itinerary_dict: dict[str, Any] | None = None,
    selected_hotel_total_inr: float | None = None,
    selected_transport_inr: float | None = None,
    accommodation_pref: str = "Standard hotel",
    travel_prefs: list[str] | None = None,
) -> BudgetBreakdown:
    safe_days = max(1, int(days))
    safe_travellers = max(1, int(travellers))
    budget = max(0.0, float(total_budget_inr))
    prefs = set(travel_prefs or [])

    allocations = {cat: round(budget * DEFAULT_SHARES[cat], 2) for cat in BUDGET_CATEGORIES}

    # Estimate category expenses transparently from itinerary + optional API quotes
    itinerary_days = (itinerary_dict or {}).get("days") or []
    sightseeing_est = 0.0
    activities_est = 0.0
    food_est = 0.0
    local_transport_est = 0.0

    if itinerary_days:
        for d in itinerary_days:
            for slot_key in ("morning", "afternoon", "evening"):
                for act in d.get(slot_key) or []:
                    fee = float(act.get("estimated_entrance_fee_inr") or 0.0)
                    title_l = (act.get("title") or "").lower()
                    if any(k in title_l for k in ("trek", "raft", "safari", "paragliding", "climb", "tour", "class", "workshop", "boat")):
                        activities_est += fee
                    else:
                        sightseeing_est += fee
            for r in d.get("restaurants") or []:
                food_est += float(r.get("estimated_meal_cost_inr") or 0.0) * safe_travellers
            local_transport_est += max(300.0 * safe_travellers, float(d.get("estimated_daily_cost_inr") or 0.0) * 0.15)
    else:
        # Baseline per-day estimate when itinerary is not yet generated
        daily_base = 1200.0 if "Budget travel" in prefs else 2200.0
        food_est = round(daily_base * 0.45 * safe_days * safe_travellers, 2)
        sightseeing_est = round(daily_base * 0.25 * safe_days * safe_travellers, 2)
        activities_est = round(daily_base * 0.20 * safe_days * safe_travellers, 2)
        local_transport_est = round(daily_base * 0.10 * safe_days * safe_travellers, 2)

    if selected_hotel_total_inr is not None and selected_hotel_total_inr > 0:
        accommodation_est = round(float(selected_hotel_total_inr), 2)
    else:
        per_night_map = {
            "Hostel": 900.0,
            "Budget hotel": 1800.0,
            "Homestay": 2200.0,
            "Standard hotel": 3500.0,
            "Premium hotel": 6500.0,
            "Luxury hotel": 12000.0,
        }
        nights = max(1, safe_days - 1)
        rooms = max(1, (safe_travellers + 1) // 2)
        accommodation_est = round(per_night_map.get(accommodation_pref, 3500.0) * nights * rooms, 2)

    if selected_transport_inr is not None and selected_transport_inr > 0:
        transport_est = round(float(selected_transport_inr), 2)
    else:
        transport_est = round(allocations["Transportation"], 2)

    shopping_est = round(0.0 if "Budget travel" in prefs else allocations["Shopping"], 2)
    emergency_est = round(budget * 0.05, 2)

    category_est = {
        "Transportation": round(transport_est, 2),
        "Accommodation": round(accommodation_est, 2),
        "Food": round(food_est, 2),
        "Sightseeing": round(sightseeing_est, 2),
        "Activities": round(activities_est, 2),
        "Local transportation": round(local_transport_est, 2),
        "Shopping": round(shopping_est, 2),
        "Emergency expenses": round(emergency_est, 2),
    }

    estimated_total = round(sum(category_est.values()), 2)
    remaining = round(budget - estimated_total, 2)
    per_person = round(estimated_total / safe_travellers, 2)
    per_day = round(estimated_total / safe_days, 2)
    utilization = round((estimated_total / budget) * 100.0, 1) if budget > 0 else 0.0
    is_within = estimated_total <= budget

    alternatives: list[str] = []
    if not is_within:
        deficit = round(estimated_total - budget, 2)
        alternatives = [
            f"Estimated spend exceeds your budget by ₹{deficit:,.0f} — switch from '{accommodation_pref}' to a Hostel, Homestay, or Budget hotel.",
            "Replace paid or guided tours with free viewpoints, public parks, heritage walks, and self-guided sightseeing.",
            "Swap intercity flights for trains, sleeper buses, or shared cabs where route timing allows.",
            "Eat at local eateries, street-food hubs, and casual dhabas/cafes instead of fine-dining venues.",
            "Trim discretionary shopping and cap paid adventure activities to one signature experience.",
        ]

    return BudgetBreakdown(
        total_budget_inr=budget,
        estimated_total_inr=estimated_total,
        remaining_budget_inr=remaining,
        cost_per_person_inr=per_person,
        cost_per_day_inr=per_day,
        utilization_percent=utilization,
        is_within_budget=is_within,
        category_allocations_inr=allocations,
        category_estimated_inr=category_est,
        cost_type_label="Estimated Expense (Verify Live Quotes Before Booking)",
        alternatives=alternatives,
        last_updated=utc_now_iso(),
    )