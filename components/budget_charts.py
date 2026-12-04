from typing import Any
import plotly.graph_objects as go
import streamlit as st
from utils.helpers import format_currency


def render_budget_charts(budget_dict: dict[str, Any], currency: str = "INR") -> None:
    alloc = budget_dict.get("category_allocations_inr") or {}
    est = budget_dict.get("category_estimated_inr") or {}
    categories = list(alloc.keys())

    if not categories:
        st.info("No budget category data available yet.")
        return

    fig = go.Figure()
    fig.add_trace(go.Bar(name="Budget Allocation", x=categories, y=[float(alloc.get(c, 0.0)) for c in categories]))
    fig.add_trace(go.Bar(name="Estimated Spend", x=categories, y=[float(est.get(c, 0.0)) for c in categories]))
    fig.update_layout(
        barmode="group",
        title="Category Allocation vs. Estimated Spend (Base INR)",
        xaxis_tickangle=-25,
        height=420,
        margin=dict(l=20, r=20, t=50, b=80),
    )
    st.plotly_chart(fig, width="stretch")

    donut = go.Figure(
        data=[
            go.Pie(
                labels=categories,
                values=[float(est.get(c, 0.0)) for c in categories],
                hole=0.45,
            )
        ]
    )
    donut.update_layout(title="Estimated Cost Share by Category", height=360)
    st.plotly_chart(donut, width="stretch")

    st.caption(
        f"Note: Values computed in INR and displayed in {currency} "
        f"({format_currency(budget_dict.get('estimated_total_inr', 0.0), currency)} estimated total). "
        f"{budget_dict.get('cost_type_label', '')}"
    )