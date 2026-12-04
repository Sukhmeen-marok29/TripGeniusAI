from typing import Any
import streamlit as st
from utils.helpers import format_currency


def render_hotel_cards(
    hotels: list[dict[str, Any]],
    currency: str,
    state: dict[str, Any],
) -> None:
    if not hotels:
        st.warning("No hotel records returned from connected APIs.")
        return

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        max_nightly_inr = st.slider(
            "Max Price / Night (INR, when priced)",
            min_value=500,
            max_value=50000,
            value=20000,
            step=500,
        )
    with col_f2:
        min_rating = st.selectbox("Minimum Rating", options=[0.0, 3.0, 3.5, 4.0, 4.5], index=0)
    with col_f3:
        name_filter = st.text_input("Filter by Hotel / Area", value="").strip().lower()

    filtered: list[dict[str, Any]] = []
    for h in hotels:
        nightly = h.get("price_per_night_inr")
        if isinstance(nightly, (int, float)) and nightly > max_nightly_inr:
            continue
        rating = h.get("rating")
        if min_rating > 0 and (not isinstance(rating, (int, float)) or rating < min_rating):
            continue
        haystack = f"{h.get('name', '')} {h.get('address', '')}".lower()
        if name_filter and name_filter not in haystack:
            continue
        filtered.append(h)

    st.write(f"Showing **{len(filtered)}** of **{len(hotels)}** returned hotels.")

    for idx, h in enumerate(filtered):
        with st.container(border=True):
            c_img, c_info, c_act = st.columns([1.2, 2.8, 1.5])
            with c_img:
                if h.get("photo_url"):
                    st.image(h["photo_url"], use_container_width=True)
                else:
                    st.caption("No photo from API")
            with c_info:
                st.markdown(f"### {h.get('name')}")
                st.write(f"**Address:** {h.get('address') or 'Not provided'}")
                rating_txt = (
                    f"{h['rating']} ({h.get('review_count') or 0} reviews)"
                    if isinstance(h.get("rating"), (int, float))
                    else "Rating not provided by API"
                )
                st.write(f"**Rating:** {rating_txt} | **Source:** {h.get('source')}")
                st.write(f"**Rooms / Availability:** {h.get('room_availability')}")
                st.write(f"**Cancellation:** {h.get('cancellation_policy')} | **Check-in/out:** {h.get('check_in_out')}")
                st.write(f"**Facilities:** {', '.join(h.get('facilities') or ['Not provided'])}")
            with c_act:
                nightly = h.get("price_per_night_inr")
                total_acc = h.get("total_accommodation_inr")
                if isinstance(nightly, (int, float)) and isinstance(total_acc, (int, float)):
                    st.metric("Price / Night", format_currency(nightly, currency))
                    st.write(f"**Total Stay:** {format_currency(total_acc, currency)}")
                    st.caption("Verified from API response")
                else:
                    st.write("**Price:** Not provided by API")
                    st.caption("No fabricated price shown")

                if st.button("Select for Budget", key=f"sel_hotel_{idx}_{h.get('name')}"):
                    state["selected_hotel"] = h
                    st.success("Selected hotel applied to Budget Dashboard.")

                if h.get("booking_url"):
                    st.link_button("Open Map / Booking Link", h["booking_url"])

    if len(filtered) >= 2:
        st.divider()
        st.markdown("### Side-by-Side Comparison (Top Matches)")
        comp_names = [h["name"] for h in filtered[:5]]
        selected_names = st.multiselect("Select hotels to compare", options=comp_names, default=comp_names[: min(3, len(comp_names))])
        if selected_names:
            rows = []
            for h in filtered:
                if h["name"] in selected_names:
                    nightly = h.get("price_per_night_inr")
                    total_acc = h.get("total_accommodation_inr")
                    rows.append(
                        {
                            "Hotel": h["name"],
                            "Price/Night": format_currency(nightly, currency) if isinstance(nightly, (int, float)) else "Not provided",
                            "Total Stay": format_currency(total_acc, currency) if isinstance(total_acc, (int, float)) else "Not provided",
                            "Rating": h.get("rating") if isinstance(h.get("rating"), (int, float)) else "N/A",
                            "Rooms": h.get("room_availability"),
                            "Source": h.get("source"),
                        }
                    )
            st.dataframe(rows, use_container_width=True)