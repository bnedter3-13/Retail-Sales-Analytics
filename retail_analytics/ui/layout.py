"""Shared page elements: view context, header with the synthetic-data notice, KPI cards, empty and
blocked states, and the chart helper."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .. import config
from .. import formatting as fmt
from ..charts import PLOTLY_CONFIG
from ..filters import FilterDomain, FilteredData, FilterSpec
from ..metrics import KPIResult
from . import state

WORD_JOINER = "⁠"


@dataclass(frozen=True)
class ViewContext:
    """Everything a view needs for one rerun (built once from one filter state)."""

    full: pd.DataFrame
    domain: FilterDomain
    spec: FilterSpec
    fd: FilteredData
    kpis: KPIResult
    observed: tuple[dt.date, dt.date]
    metadata: dict


def md(text: str) -> str:
    """Escape '$' so Streamlit Markdown does not render currency as LaTeX; keep '−$' on one line."""
    return text.replace("−$", "−" + WORD_JOINER + "$").replace("$", "\\$")


def note(text: str) -> None:
    """Secondary text at full text colour (``st.caption`` renders below 4.5:1 contrast)."""
    st.markdown(f":small[{text}]")


def synthetic_notice() -> None:
    """Always-visible notice: the first element of every page, including empty, blocked and error states."""
    st.info(f"**{config.SYNTHETIC_NOTICE}**", icon=":material/science:")


def header(view_title: str, ctx: ViewContext | None = None) -> None:
    """View title and reporting period (the synthetic-data notice is rendered once, above, by the app)."""
    st.title(view_title)
    if ctx is not None:
        p = ctx.fd.period
        st.markdown(f"**Reporting period:** {fmt.period_label(p.start_date, p.end_date)} · "
                    f"**{fmt.integer(ctx.kpis.transaction_lines)}** matching order lines")


def plot(fig: go.Figure, key: str) -> None:
    st.plotly_chart(fig, theme=None, config=PLOTLY_CONFIG, key=key)


def kpi_cards(k: KPIResult) -> None:
    """Six KPI cards (three per row on wide screens; they stack on narrow screens). Sales and profit
    use compact values; the exact amount is in the card's help text."""
    cards = [
        ("Total Sales", fmt.compact_currency(k.total_sales),
         f"Exact: {fmt.currency(k.total_sales)}. Sum of net sales of the selected order lines."),
        ("Total Profit", fmt.compact_currency(k.total_profit),
         f"Exact: {fmt.currency(k.total_profit)}. Sum of profit of the selected lines; losses are negative."),
        ("Orders", fmt.integer(k.total_orders), "Distinct orders represented by the selected lines."),
        ("Total Quantity", fmt.integer(k.total_quantity), "Units sold on the selected lines."),
        ("Profit Margin", fmt.percent(k.profit_margin_pct),
         "Total profit ÷ total sales × 100 (a ratio of sums). N/A when sales are 0."),
        ("Average Order Value", fmt.currency(k.average_order_value),
         "Selected-line sales ÷ distinct orders represented by those lines. Under category or product filters "
         "this is not necessarily the full value of those orders. N/A when there are no orders."),
    ]
    for row in (cards[0:3], cards[3:6]):
        cols = st.columns(3)
        for col, (label, value, help_text) in zip(cols, row):
            col.metric(label, value, help=md(help_text), border=True)


def empty_state() -> None:
    st.info("**No matching records.** No order lines match the current filters. Your selections are kept; "
            "totals are 0 and ratios are N/A. Change a filter or reset to see all data.", icon=":material/filter_alt_off:")
    st.button("Reset filters", on_click=state.reset_filters, args=(st.session_state["_domain"],), key="reset_empty")


def blocked_state(errors: list[str]) -> None:
    st.error("**This link contains filter values that cannot be applied safely**, so no results are shown "
             "(showing all data instead could be misleading).\n\n" + "\n".join(f"- {e}" for e in errors),
             icon=":material/error:")
    c1, c2, _ = st.columns([1.3, 1, 2])
    c1.button("Use the valid filters shown", on_click=state.accept_valid_filters, key="accept_valid")
    c2.button("Reset filters", on_click=state.reset_filters, args=(st.session_state["_domain"],), key="reset_blocked")
    note("The sidebar shows the valid parts of the link. Changing any filter also applies the selection.")


def context_note() -> None:
    note("Selected-period totals use only the selected dates. Month-over-month, year-over-year and 3-month "
         "moving-average values may use earlier months (same non-date filters) as comparison context; those months "
         "are never added to totals.")
