"""View 1 — Executive Overview."""

from __future__ import annotations

import streamlit as st

from ... import aggregations as A
from ... import charts as C
from ... import temporal as T
from ...insights import overview_insights
from ..layout import ViewContext, empty_state, header, kpi_cards, md, note, plot

TITLE = "Executive Overview"


def render(ctx: ViewContext) -> None:
    header(TITLE, ctx)
    kpi_cards(ctx.kpis)
    if ctx.fd.is_empty:
        empty_state()
        return
    monthly = T.monthly_series(ctx.fd)
    vis = ctx.fd.visible
    categories = A.category_summary(vis)
    left, right = st.columns(2)
    with left:
        plot(C.monthly_sales_trend(monthly), "ov_sales")
    with right:
        plot(C.monthly_profit_trend(monthly), "ov_profit")
    left, right = st.columns(2)
    with left:
        plot(C.group_panels(categories, "category", "Category performance"), "ov_categories")
    with right:
        plot(C.group_panels(A.region_summary(vis), "region", "Regional performance"), "ov_regions")
    st.subheader("Key observations")
    for line in overview_insights(ctx.kpis, monthly, categories):
        st.markdown(md(f"- {line}"))
    note("Observations describe the current selection of the synthetic dataset only; they are descriptive, "
         "not causal, and are not findings about a real business.")
