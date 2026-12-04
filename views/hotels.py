from typing import Any
import streamlit as st
from components.hotel_cards import render_hotel_cards


def render_hotels_page(state: dict[str, Any]) -> None:
    st.header("Hotel Finder & Comparison")
    currency = state.get("currency", "INR")
    meta = state.get("hotel_meta") or {}
    hotels = state.get("hotels") or []

    for msg in meta.get("messages") or []:
        st.warning(msg)

    if meta.get("last_updated"):
        st.caption(
            f"Sources: {', '.join(meta.get('sources') or ['None'])} | "
            f"Last updated: {meta.get('last_updated')}"
        )

    render_hotel_cards(hotels, currency, state)