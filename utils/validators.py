from datetime import date
from typing import Any


def validate_trip_inputs(data: dict[str, Any]) -> tuple[bool, list[str]]:
    errors: list[str] = []

    starting_city = (data.get("starting_city") or "").strip()
    destination = (data.get("destination") or "").strip()
    departure_date: date | None = data.get("departure_date")
    return_date: date | None = data.get("return_date")
    adults = int(data.get("adults") or 0)
    children = int(data.get("children") or 0)
    budget_inr = float(data.get("budget_inr") or 0.0)

    if not starting_city:
        errors.append("Starting city is required.")
    if not destination:
        errors.append("Destination city or country is required.")
    if starting_city and destination and starting_city.lower() == destination.lower():
        errors.append("Starting city and destination should be different.")

    if not departure_date or not return_date:
        errors.append("Both departure date and return date are required.")
    elif return_date < departure_date:
        errors.append("Return date cannot be earlier than departure date.")

    if adults < 1:
        errors.append("At least 1 adult traveller is required.")
    if children < 0:
        errors.append("Number of children cannot be negative.")
    if adults + children > 20:
        errors.append("Total travellers cannot exceed 20 in a single booking request.")

    if budget_inr <= 0:
        errors.append("Total budget must be greater than ₹0.")

    return (len(errors) == 0), errors