"""View 4 — Geographic & Customer Analysis (aggregates only; the dataset contains no customer records)."""

from __future__ import annotations

import streamlit as st

from ... import aggregations as A
from ... import charts as C
from ... import formatting as fmt
from ...taxonomy import STATE_CODES
from ..layout import ViewContext, empty_state, header, md, note, plot

TITLE = "Geographic & Customer Analysis"


def render(ctx: ViewContext) -> None:
    header(TITLE, ctx)
    if ctx.fd.is_empty:
        empty_state()
        return
    vis = ctx.fd.visible
    plot(C.group_panels(A.region_summary(vis), "region", "Regional sales, profit and margin"), "gc_regions")

    st.subheader("State ranking")
    states = A.state_summary(vis)
    metric = st.radio("Rank states by", list(C.STATE_RANK_METRICS), format_func=C.STATE_RANK_METRICS.get,
                      horizontal=True, key="state_metric")
    plot(C.state_ranking_bars(states, metric), "gc_states")
    losses = states[states["loss_making"]]
    without = sorted(set(STATE_CODES) - set(states["state"]))
    st.markdown(md(f"**{len(states)}** of 51 jurisdictions (50 states and DC) have order lines in the selection; "
                   f"**{len(losses)}** of them are loss-making."
                   + (f" No order lines: {', '.join(without)}." if without and len(without) <= 12 else "")))
    with st.expander("State table", expanded=False):
        f = states.sort_values(["sales_rank"])
        rows = [f"| {r.sales_rank} | {fmt.markdown_cell(r.state)} ({r.state_code}) | {r.region} | {fmt.currency(r.sales)} | "
                f"{fmt.currency(r.profit)} | {fmt.percent(r.margin_pct)} | {fmt.integer(r.orders)} |" for r in f.itertuples()]
        st.markdown(md("| Sales rank | State | Region | Sales | Profit | Margin | Orders |\n"
                       "|---:|---|---|---:|---:|---:|---:|\n" + "\n".join(rows)))
    note("Regions follow the U.S. Census Bureau's four-region classification. The ranking replaces a map, so the "
         "page needs no external map service and every state's value can be compared directly.")

    st.subheader("Customer segments")
    segments = A.segment_summary(vis)
    plot(C.group_panels(segments, "segment", "Segment performance", ("sales", "profit", "margin_pct", "aov")),
         "gc_segments")
    rows = [f"| {fmt.markdown_cell(r.segment)} | {fmt.currency(r.sales)} | {fmt.percent(r.sales_share_pct, 1)} | "
            f"{fmt.currency(r.profit)} | {fmt.percent(r.margin_pct)} | {fmt.integer(r.orders)} | {fmt.currency(r.aov)} |"
            for r in segments.itertuples()]
    st.markdown(md("| Segment | Sales | Share of sales | Profit | Margin | Orders | Avg. order value |\n"
                   "|---|---:|---:|---:|---:|---:|---:|\n" + "\n".join(rows)))
    note("Segments describe the type of buyer of each synthetic order; the dataset has no customer-level records.")
