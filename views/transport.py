from typing import Any
import streamlit as st
from services.flight_service import FlightService
from utils.helpers import format_currency


def render_transport_page(state: dict[str, Any], flight_service: FlightService) -> None:
    st.header("Flight and Transportation")
    currency = state.get("currency", "INR")
    inputs = state.get("inputs") or {}

    col1, col2, col3 = st.columns(3)
    with col1:
        origin_iata = st.text_input("Origin IATA Code", value=inputs.get("origin_iata", "IXC")).upper()
    with col2:
        dest_iata = st.text_input("Destination IATA Code", value=inputs.get("dest_iata", "")).upper()
    with col3:
        adults = int(inputs.get("adults", 1))
        st.write(f"**Passengers (Adults):** {adults}")

    if st.button("Search Live Flights (Amadeus)"):
        dep = inputs.get("departure_date")
        ret = inputs.get("return_date")
        if dep:
            with st.spinner("Querying Amadeus Flight Offers API..."):
                res = flight_service.search_flights(origin_iata, dest_iata, dep, ret, adults)
                state["flights"] = res

    flight_res = state.get("flights") or {}
    if flight_res:
        st.caption(f"Source: {flight_res.get('source')} | Last updated: {flight_res.get('last_updated')}")
        if flight_res.get("message"):
            st.info(flight_res["message"])
        flights = flight_res.get("flights") or []
        if flights:
            rows = []
            for f in flights:
                p_inr = f.get("price_inr")
                rows.append(
                    {
                        "Operator": f.get("operator"),
                        "Departure": f.get("departure_at"),
                        "Arrival": f.get("arrival_at"),
                        "Duration": f.get("duration"),
                        "Stops": f.get("stops"),
                        "Fare": format_currency(p_inr, currency) if isinstance(p_inr, (int, float)) else "Not provided",
                    }
                )
            st.dataframe(rows, use_container_width=True)

    st.divider()
    st.subheader("Ground & Local Transport Guidance")
    st.write(
        "Live train, intercity bus, rental car, and local taxi schedules/fares are not polled automatically without a dedicated rail/ground API. "
        "Check official operator portals (such as IRCTC / state transport / licensed operators) for live seat availability and confirmed fares."
    )