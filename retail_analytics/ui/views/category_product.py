"""View 3 — Category & Product Performance."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ... import aggregations as A
from ... import charts as C
from ... import formatting as fmt
from ..layout import ViewContext, empty_state, header, md, note, plot

TITLE = "Category & Product Performance"


def subcategory_table_markdown(subcategories: pd.DataFrame) -> str:
    """Accessible table alternative to the treemap (same filtered aggregates)."""
    f = subcategories.sort_values(["category", "sales", "subcategory"], ascending=[True, False, True], kind="mergesort")
    rows = [f"| {fmt.markdown_cell(r.category)} | {fmt.markdown_cell(r.subcategory)} | {fmt.currency(r.sales)} | "
            f"{fmt.currency(r.profit)} | {fmt.percent(r.margin_pct)} |" for r in f.itertuples()]
    return md("| Category | Subcategory | Sales | Profit | Margin |\n|---|---|---:|---:|---:|\n" + "\n".join(rows))


def render(ctx: ViewContext) -> None:
    header(TITLE, ctx)
    if ctx.fd.is_empty:
        empty_state()
        return
    vis = ctx.fd.visible
    categories = A.category_summary(vis)
    subcategories = A.subcategory_summary(vis)
    plot(C.group_panels(categories, "category", "Category sales, profit and margin"), "cp_categories")
    left, right = st.columns([2, 3])
    with left:
        plot(C.ranked_profit_bars(subcategories, "subcategory", "Subcategory profit ranking"), "cp_sub")
    with right:
        plot(C.sales_treemap(categories, subcategories), "cp_treemap")
        with st.expander("View the treemap as a table", expanded=False):
            st.markdown(subcategory_table_markdown(subcategories))

    st.subheader("Products")
    c1, c2, _ = st.columns([1, 1, 2])
    n = c1.number_input("Products per list (top / bottom)", min_value=1, max_value=25, value=10, step=1, key="top_n")
    metric = c2.selectbox("Rank by", ["profit", "sales"], format_func=str.capitalize, key="rank_metric")
    rankings = A.product_rankings(vis, n=int(n), metric=metric)
    products = int(vis["product_id"].nunique())
    if products < n:
        note(f"Only {products} product(s) match the filters, so each list shows all of them.")
    left, right = st.columns(2)
    with left:
        plot(C.product_bars(rankings, "top", metric, f"Top {int(n)} products (by {metric})"), "cp_top")
    with right:
        plot(C.product_bars(rankings, "bottom", metric, f"Bottom {int(n)} products (by {metric})"), "cp_bottom")
    rows = [f"| {r.rank_group.capitalize()} {r.rank} | {fmt.markdown_cell(r.product_name)} | "
            f"{fmt.markdown_cell(r.subcategory)} | {fmt.currency(r.sales)} | {fmt.currency(r.profit)} | "
            f"{fmt.percent(r.margin_pct)} | {fmt.integer(r.quantity)} | {fmt.integer(r.orders)} |"
            for r in rankings.itertuples()]
    with st.expander("Product ranking table", expanded=False):
        st.markdown(md("| Rank | Product | Subcategory | Sales | Profit | Margin | Units | Orders |\n"
                       "|---|---|---|---:|---:|---:|---:|---:|\n" + "\n".join(rows)))
    note(f"{fmt.integer(products)} products match the filters. Products are identified by product ID; rankings break "
         "ties by product ID and apply no minimum-volume filter, so products with few order lines can rank highly.")
