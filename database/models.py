from typing import Any, Literal
from pydantic import BaseModel, Field


class ActivityItem(BaseModel):
    time_slot: Literal["Morning", "Afternoon", "Evening"]
    title: str
    attraction_name: str
    estimated_duration: str
    distance_from_previous: str
    recommended_transport: str
    estimated_entrance_fee_inr: float = 0.0
    notes: str = ""


class RestaurantSuggestion(BaseModel):
    name: str
    area: str
    cuisine: str
    dietary_fit: str
    estimated_meal_cost_inr: float = 0.0
    notes: str = ""


class DayItinerary(BaseModel):
    day_number: int
    date_label: str = ""
    theme: str
    morning: list[ActivityItem] = Field(default_factory=list)
    afternoon: list[ActivityItem] = Field(default_factory=list)
    evening: list[ActivityItem] = Field(default_factory=list)
    restaurants: list[RestaurantSuggestion] = Field(default_factory=list)
    estimated_daily_cost_inr: float = 0.0
    source_label: str = "AI-Generated Estimate (Unverified Live Pricing)"


class TripPlanOutput(BaseModel):
    trip_title: str
    destination_summary: str
    packing_tips: list[str] = Field(default_factory=list)
    rainy_day_plan: list[str] = Field(default_factory=list)
    days: list[DayItinerary] = Field(default_factory=list)


class BudgetBreakdown(BaseModel):
    total_budget_inr: float
    estimated_total_inr: float
    remaining_budget_inr: float
    cost_per_person_inr: float
    cost_per_day_inr: float
    utilization_percent: float
    is_within_budget: bool
    category_allocations_inr: dict[str, float]
    category_estimated_inr: dict[str, float]
    cost_type_label: str = "Estimated Expense (Verify Live Quotes Before Booking)"
    alternatives: list[str] = Field(default_factory=list)
    last_updated: str = ""


class TripRecord(BaseModel):
    trip_id: str
    created_at: str
    updated_at: str
    inputs: dict[str, Any]
    itinerary: dict[str, Any] | None = None
    budget: dict[str, Any] | None = None
    hotels: list[dict[str, Any]] = Field(default_factory=list)
    transports: list[dict[str, Any]] = Field(default_factory=list)
    restaurants: list[dict[str, Any]] = Field(default_factory=list)
    weather: dict[str, Any] | None = None