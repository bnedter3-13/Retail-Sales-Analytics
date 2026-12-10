"""View 2 — Sales Trends & Growth."""

from __future__ import annotations

import streamlit as st

from ... import charts as C
from ... import formatting as fmt
from ... import temporal as T
from ..layout import ViewContext, context_note, empty_state, header, md, note, plot

TITLE = "Sales Trends & Growth"


def render(ctx: ViewContext) -> None:
    header(TITLE, ctx)
    if ctx.fd.is_empty:
        empty_state()
        return
    monthly = T.monthly_series(ctx.fd)
    annual = T.annual_summary(ctx.fd)
    partial_months = [fmt.month_label(m) for m, s in zip(monthly["year_month"], monthly["month_status"]) if s != "complete"]
    partial_years = [str(y) for y, s in zip(annual["order_year"], annual["year_status"]) if s != "complete"]
    if partial_months or partial_years:
        st.warning("**Partial periods selected.** "
                   + (f"Months only partly selected: {', '.join(partial_months)} — their growth and moving average "
                      "are not shown. " if partial_months else "")
                   + (f"Years only partly selected: {', '.join(partial_years)} — not compared with full years and "
                      "not annualized." if partial_years else ""), icon=":material/warning:")
    context_note()

    plot(C.monthly_sales_trend(monthly), "tr_sales")
    plot(C.monthly_profit_trend(monthly), "tr_profit")

    st.subheader("Growth")
    left, right = st.columns(2)
    with left:
        plot(C.growth_bars(monthly, "sales_mom_pct", "sales_mom_status", "Month-over-month sales growth"), "tr_mom")
    with right:
        plot(C.growth_bars(monthly, "sales_yoy_pct", "sales_yoy_status",
                           "Year-over-year sales growth (vs. the same month last year)"), "tr_yoy")
    note("Grey × = growth not available (no comparison month in the data, zero comparison value, or a partially "
         "selected month); hover shows the reason. Unavailable values are never drawn as 0 %.")

    st.subheader("Seasonality and annual performance")
    plot(C.seasonality_heatmap(T.seasonality_matrix(ctx.fd)), "tr_heatmap")
    left, right = st.columns(2)
    with left:
        plot(C.annual_panels(annual), "tr_annual")
    with right:
        plot(C.quarterly_share_bars(T.quarterly_summary(ctx.fd)), "tr_quarters")
    rows = [f"| {int(r.order_year)} | {r.year_status.replace('_', ' ')} | {fmt.currency(r.sales)} | "
            f"{fmt.percent(r.sales_growth_pct, 2, True)} | {fmt.currency(r.profit)} | {fmt.percent(r.margin_pct)} |"
            for r in annual.itertuples()]
    st.markdown(md("| Year | Period | Sales | Sales growth | Profit | Margin |\n|---|---|---:|---:|---:|---:|\n"
                   + "\n".join(rows)))
    note("Annual growth compares complete calendar years only; N/A = the year or its previous year is not "
         "completely available in the selection.")
