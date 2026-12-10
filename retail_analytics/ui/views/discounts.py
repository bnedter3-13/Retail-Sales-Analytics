"""View 5 — Discount & Profitability."""

from __future__ import annotations

import streamlit as st

from ... import aggregations as A
from ... import charts as C
from ... import formatting as fmt
from ..layout import ViewContext, empty_state, header, md, note, plot

TITLE = "Discount & Profitability"
STATUS = {"ok": "", "too_few_observations": "fewer than two order lines",
          "constant_variable": "discount or profit does not vary in this selection"}


def render(ctx: ViewContext) -> None:
    header(TITLE, ctx)
    if ctx.fd.is_empty:
        empty_state()
        return
    vis = ctx.fd.visible
    bands = A.discount_band_summary(vis)
    plot(C.discount_band_panels(bands), "dc_bands")
    rows = [f"| {b.discount_band} | {fmt.integer(b.lines)} | {fmt.currency(b.sales)} | {fmt.currency(b.profit)} | "
            f"{fmt.percent(b.margin_pct)} | {fmt.integer(b.loss_lines)} | {fmt.percent(b.loss_line_pct, 1)} |"
            for b in bands.itertuples()]
    st.markdown(md("| Discount band | Lines | Sales | Profit | Margin | Loss-making lines | Loss-line rate |\n"
                   "|---|---:|---:|---:|---:|---:|---:|\n" + "\n".join(rows)))
    note(md("Bands: No discount = 0 · Low = above 0 up to 10 % · Medium = above 10 % up to 25 % · High = above 25 %. "
            "A loss-making line has profit below $0 (zero profit is not a loss)."))

    st.subheader("Discount vs. profit")
    corr = A.discount_profit_correlation(vis)
    c1, c2, c3 = st.columns(3)
    c1.metric("Pearson correlation", fmt.coefficient(corr.pearson), border=True,
              help="Linear association between line discount and line profit (−1 to 1).")
    c2.metric("Spearman correlation", fmt.coefficient(corr.spearman), border=True,
              help="Rank association: Pearson correlation of average ranks (ties share their mean rank).")
    c3.metric("Order lines", fmt.integer(corr.observations), border=True)
    if corr.status != "ok":
        st.info(f"Correlations are N/A: {STATUS[corr.status]}.")
    plot(C.discount_profit_scatter(vis["discount"].to_numpy(), vis["profit"].to_numpy()), "dc_scatter")
    note(f"Each point is one order line (discount and profit only). Points overlap at the {corr.distinct_discounts} "
         "discount levels present in the selection.")
    st.markdown("**Interpretation.** In this synthetic dataset, higher discounts are *associated* with lower line "
                "profit. The generator applies discounts to list prices while unit costs are unaffected, so the "
                "relationship is partly built into the simulation; it is not empirical evidence about real "
                "retailers, and correlation alone does not establish causation.")
