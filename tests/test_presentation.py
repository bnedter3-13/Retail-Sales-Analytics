"""Formatting, chart payloads (privacy, no external resources) and insights."""

from __future__ import annotations

import json
import math

import pytest

from retail_analytics import aggregations as A
from retail_analytics import charts as C
from retail_analytics import formatting as fmt
from retail_analytics import temporal as T
from retail_analytics.filters import FilterSpec, apply_filters
from retail_analytics.insights import overview_insights
from retail_analytics.metrics import compute_kpis


@pytest.mark.parametrize("func,value,expected", [
    (fmt.currency, 1234.5, "$1,234.50"), (fmt.currency, -87.254, "−$87.25"), (fmt.currency, math.nan, "N/A"),
    (fmt.currency, -0.001, "$0.00"), (fmt.compact_currency, 4_949_087, "$4.95M"),
    (fmt.compact_currency, -7_800, "−$7.8K"), (fmt.compact_currency, 512.2, "$512"),
    (fmt.integer, 12698, "12,698"), (fmt.coefficient, -0.43216, "−0.4322"),
])
def test_formatting(func, value, expected):
    assert func(value) == expected


def test_percent_formatting():
    assert fmt.percent(12.5) == "12.50%" and fmt.percent(-1.75, signed=True) == "−1.75%"
    assert fmt.percent(4.2, signed=True) == "+4.20%" and fmt.percent(None) == "N/A" and fmt.percent(-0.001) == "0.00%"


@pytest.fixture(scope="module")
def figures(frame, domain):
    fd = apply_filters(frame, FilterSpec(), domain)
    vis = fd.visible
    monthly = T.monthly_series(fd)
    cats, subs = A.category_summary(vis), A.subcategory_summary(vis)
    return {
        "sales": C.monthly_sales_trend(monthly), "profit": C.monthly_profit_trend(monthly),
        "mom": C.growth_bars(monthly, "sales_mom_pct", "sales_mom_status", "MoM"),
        "heatmap": C.seasonality_heatmap(T.seasonality_matrix(fd)), "annual": C.annual_panels(T.annual_summary(fd)),
        "quarters": C.quarterly_share_bars(T.quarterly_summary(fd)), "groups": C.group_panels(cats, "category", "t"),
        "ranked": C.ranked_profit_bars(subs, "subcategory", "t"), "treemap": C.sales_treemap(cats, subs),
        "products": C.product_bars(A.product_rankings(vis), "top", "profit", "t"),
        "states": C.state_ranking_bars(A.state_summary(vis), "profit"),
        "bands": C.discount_band_panels(A.discount_band_summary(vis)),
        "scatter": C.discount_profit_scatter(vis["discount"], vis["profit"]),
    }


def test_figures_carry_no_identifiers_or_external_resources(frame, figures):
    order_ids = set(frame["order_id"].head(500))
    for name, fig in figures.items():
        payload = fig.to_json()
        assert not any(o in payload for o in order_ids), name
        assert "http://" not in payload and "https://" not in payload, name
        spec = json.loads(payload)
        assert {t["type"] for t in spec["data"]} <= {"scatter", "bar", "heatmap", "treemap"}, name
        layout_keys = set(spec["layout"]) - {"template"}       # the default template only styles trace types
        assert not layout_keys & {"geo", "mapbox", "map", "images"}, name
        assert not any(k.startswith(("geo", "mapbox", "map")) for k in layout_keys), name


def test_scatter_contains_only_two_numeric_arrays(figures):
    for trace in figures["scatter"].data:
        assert trace.customdata is None and trace.text is None and trace.ids is None
        assert len(trace.x) == len(trace.y)


def test_state_ranking_lists_every_state_with_records_and_marks_losses(frame, figures):
    bars = figures["states"].data[0]
    assert len(bars.y) == frame["state"].nunique() == 51
    assert all(label.endswith(")") for label in bars.y)
    for metric in ("sales", "margin_pct"):
        assert len(C.state_ranking_bars(A.state_summary(frame), metric).data[0].x) == 51
    with pytest.raises(ValueError):
        C.state_ranking_bars(A.state_summary(frame), "orders")


def test_unavailable_growth_is_not_drawn_as_zero_bar(figures):
    bar, unavailable = figures["mom"].data[0], figures["mom"].data[1]
    assert unavailable.name == "Not available" and len(bar.x) + len(unavailable.x) == 48


def test_empty_figures(frame, domain):
    fd = apply_filters(frame, FilterSpec(start_date=frame["order_date"].min().date(),
                                         end_date=frame["order_date"].min().date(), states=("Alaska",)), domain)
    assert fd.is_empty
    assert C.state_ranking_bars(A.state_summary(fd.visible)).layout.annotations[0].text.startswith("No data")
    assert C.discount_profit_scatter([], []).layout.annotations


def test_insights_are_descriptive_and_filter_aware(frame, domain):
    for spec in (FilterSpec(), FilterSpec(categories=("Lifestyle",))):
        fd = apply_filters(frame, spec, domain)
        lines = overview_insights(compute_kpis(fd.visible), T.monthly_series(fd), A.category_summary(fd.visible))
        assert lines and all("cause" not in line and "will " not in line for line in lines)
    fd = apply_filters(frame, FilterSpec(categories=("Lifestyle",)), domain)
    lines = overview_insights(compute_kpis(fd.visible), T.monthly_series(fd), A.category_summary(fd.visible))
    assert any(line.startswith("Only Lifestyle") for line in lines)
