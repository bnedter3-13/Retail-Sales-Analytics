"""The analytical engine reconciles with independent reference calculations (tests/reference.py).

Tolerances: money sums rel 1e-12 / abs 1e-6 (engine sums in float64, the reference with math.fsum);
percentages and ratios abs 1e-9; correlations abs 1e-12; counts exact.
"""

from __future__ import annotations

import math

import pytest

from retail_analytics import aggregations as A
from retail_analytics import temporal as T
from retail_analytics.filters import FilterSpec, apply_filters
from retail_analytics.metrics import compute_kpis

from . import reference as ref
from .conftest import d

MONEY = dict(rel=1e-12, abs=1e-6)
RATIO = dict(rel=0, abs=1e-9)

SCENARIOS = {
    "all": {},
    "year_2022": {"start": d("2022-01-01"), "end": d("2022-12-31")},
    "partial_months": {"start": d("2022-03-15"), "end": d("2023-06-10")},
    "single_day": {"start": d("2023-11-24"), "end": d("2023-11-24")},
    "west": {"regions": ("West",)},
    "two_regions": {"regions": ("Midwest", "South")},
    "states": {"regions": ("Northeast",), "states": ("New York", "Vermont")},
    "electronics": {"categories": ("Electronics",)},
    "computers": {"categories": ("Electronics",), "subcategories": ("Computers",)},
    "office_enterprise": {"categories": ("Office & Stationery",), "segments": ("Enterprise",)},
    "lifestyle_2024_q4": {"categories": ("Lifestyle",), "start": d("2024-10-01"), "end": d("2024-12-31")},
    "small_state_month": {"states": ("Delaware",), "start": d("2023-01-01"), "end": d("2023-03-31")},
    "segments_two": {"segments": ("Individual", "Small Business")},
    "texas_furniture": {"states": ("Texas",), "subcategories": ("Home Furniture",)},
    "start_of_coverage": {"start": d("2021-01-01"), "end": d("2021-06-30")},
    "end_of_coverage": {"start": d("2024-07-01"), "end": d("2024-12-31")},
}


def spec_of(s: dict) -> FilterSpec:
    return FilterSpec(start_date=s.get("start"), end_date=s.get("end"),
                      **{k: tuple(s.get(k, ())) for k in ("regions", "states", "categories", "subcategories", "segments")})


@pytest.fixture(scope="module")
def cases(frame, domain, rows):
    out = {}
    for name, s in SCENARIOS.items():
        out[name] = (apply_filters(frame, spec_of(s), domain), ref.select(rows, s), s)
    return out


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_kpis(cases, name):
    fd, sel, _ = cases[name]
    got, exp = compute_kpis(fd.visible).as_dict(), ref.kpis(sel)
    assert len(sel) > 0
    for key in ("total_orders", "total_quantity", "transaction_lines"):
        assert got[key] == exp[key]
    for key in ("total_sales", "total_profit", "average_order_value"):
        assert got[key] == pytest.approx(exp[key], **MONEY)
    assert got["profit_margin_pct"] == pytest.approx(exp["profit_margin_pct"], **RATIO)


@pytest.mark.parametrize("func,key", [
    (A.category_summary, lambda r: r["category"]), (A.region_summary, lambda r: r["region"]),
    (A.segment_summary, lambda r: r["segment"]),
])
@pytest.mark.parametrize("name", ["all", "partial_months", "west", "electronics"])
def test_group_summaries(cases, name, func, key):
    fd, sel, _ = cases[name]
    got = func(fd.visible)
    exp = ref.group(sel, key)
    assert len(got) == len(exp)
    for row in got.itertuples():
        e = exp[getattr(row, got.columns[0])]
        assert (row.orders, row.lines, row.quantity) == (e["orders"], e["lines"], e["quantity"])
        assert row.sales == pytest.approx(e["sales"], **MONEY) and row.profit == pytest.approx(e["profit"], **MONEY)
        assert row.margin_pct == pytest.approx(e["margin_pct"], **RATIO)
        assert row.aov == pytest.approx(e["aov"], **MONEY)
    ranks = got.sort_values("sales_rank")
    assert list(ranks["sales"]) == sorted(ranks["sales"], reverse=True)


@pytest.mark.parametrize("name", ["all", "year_2022", "texas_furniture"])
def test_subcategory_state_and_product_summaries(cases, name):
    fd, sel, _ = cases[name]
    sub = A.subcategory_summary(fd.visible)
    exp = ref.group(sel, lambda r: (r["category"], r["subcategory"]))
    assert {(r.category, r.subcategory): round(r.profit, 6) for r in sub.itertuples()} == \
        {k: round(v["profit"], 6) for k, v in exp.items()}
    states = A.state_summary(fd.visible)
    exp = ref.group(sel, lambda r: r["state"])
    assert set(states["state"]) == set(exp)
    for r in states.itertuples():
        assert r.sales == pytest.approx(exp[r.state]["sales"], **MONEY)
        assert r.loss_making == (exp[r.state]["profit"] < 0)
    products = A.product_summary(fd.visible)
    exp = ref.group(sel, lambda r: r["product_id"])
    assert len(products) == len(exp)
    for r in products.itertuples():
        assert r.profit == pytest.approx(exp[r.product_id]["profit"], **MONEY)
        assert r.quantity == exp[r.product_id]["quantity"]


def test_product_rankings_are_stable_and_complete(cases):
    fd, sel, _ = cases["all"]
    rk = A.product_rankings(fd.visible, n=10, metric="profit")
    exp = ref.group(sel, lambda r: r["product_id"])
    expected_top = sorted(exp, key=lambda k: (-exp[k]["profit"], k))[:10]
    expected_bottom = sorted(exp, key=lambda k: (exp[k]["profit"], k))[:10]
    assert list(rk[rk.rank_group == "top"]["product_id"]) == expected_top
    assert list(rk[rk.rank_group == "bottom"]["product_id"]) == expected_bottom
    assert any(v["profit"] < 0 for v in exp.values())         # loss-making products exist


@pytest.mark.parametrize("name", ["all", "computers", "lifestyle_2024_q4"])
def test_discount_bands(cases, name):
    fd, sel, _ = cases[name]
    got = A.discount_band_summary(fd.visible)
    exp = ref.group(sel, lambda r: ref.discount_band(r["discount"]))
    assert len(got) == 4
    for r in got.itertuples():
        e = exp.get(r.discount_band)
        if e is None:
            assert r.lines == 0 and r.sales == 0 and math.isnan(r.margin_pct)
        else:
            assert (r.lines, r.loss_lines) == (e["lines"], e["loss_lines"])
            assert r.profit == pytest.approx(e["profit"], **MONEY)


@pytest.mark.parametrize("name", ["all", "west", "computers", "small_state_month"])
def test_correlations(cases, name):
    fd, sel, _ = cases[name]
    got = A.discount_profit_correlation(fd.visible)
    x, y = [r["discount"] for r in sel], [r["profit"] for r in sel]
    exp_p, exp_s = ref.pearson(x, y), ref.spearman(x, y)
    for g, e in ((got.pearson, exp_p), (got.spearman, exp_s)):
        assert (math.isnan(g) and math.isnan(e)) or g == pytest.approx(e, rel=0, abs=1e-12)
    assert got.observations == len(sel)


def _same(a, b, tol):
    return (math.isnan(a) and math.isnan(b)) or a == pytest.approx(b, **tol)


@pytest.mark.parametrize("name", ["all", "year_2022", "partial_months", "computers", "start_of_coverage",
                                  "end_of_coverage", "small_state_month"])
def test_monthly_series_growth_and_moving_average(cases, rows, name):
    fd, _sel, s = cases[name]
    got = T.monthly_series(fd)
    exp = ref.monthly_reference(rows, s)
    assert [(p.year, p.month) for p in got["year_month"]] == [e["ym"] for e in exp]       # chronological
    for g, e in zip(got.itertuples(), exp):
        assert (g.month_status == "complete") == e["complete"]
        assert g.sales == pytest.approx(e["sales"], **MONEY) and g.profit == pytest.approx(e["profit"], **MONEY)
        for col in ("sales_mom_pct", "sales_yoy_pct", "profit_mom_pct", "profit_yoy_pct"):
            assert _same(getattr(g, col), e[col], RATIO), (name, e["ym"], col)
        assert _same(g.sales_ma3, e["sales_ma3"], MONEY), (name, e["ym"])


def test_first_months_have_no_comparison_and_never_zero(cases):
    got = T.monthly_series(cases["all"][0])
    assert math.isnan(got.loc[0, "sales_mom_pct"]) and got.loc[0, "sales_mom_status"] == "no_prior_period"
    assert got.loc[:11, "sales_yoy_pct"].isna().all()
    assert got.loc[:1, "sales_ma3"].isna().all() and not math.isnan(got.loc[2, "sales_ma3"])


def test_comparison_context_never_enters_totals(cases):
    fd, sel, _ = cases["year_2022"]
    assert len(fd.context) > len(fd.visible)
    assert float(T.monthly_series(fd)["sales"].sum()) == pytest.approx(ref.kpis(sel)["total_sales"], **MONEY)


@pytest.mark.parametrize("name", ["all", "year_2022", "partial_months", "electronics", "end_of_coverage"])
def test_annual_summary(cases, rows, name):
    fd, _sel, s = cases[name]
    got = T.annual_summary(fd)
    exp = ref.annual_reference(rows, s)
    assert list(got["order_year"]) == list(exp)
    for g in got.itertuples():
        e = exp[g.order_year]
        assert g.sales == pytest.approx(e["sales"], **MONEY)
        assert (g.year_status == "complete") == e["complete"]
        assert _same(g.sales_growth_pct, e["sales_growth_pct"], RATIO)
        assert _same(g.profit_growth_pct, e["profit_growth_pct"], RATIO)


def test_negative_annual_growth_exists_and_is_reported(cases, rows):
    exp = ref.annual_reference(rows, {})
    assert any(v["sales_growth_pct"] < 0 for v in exp.values() if not math.isnan(v["sales_growth_pct"])) or \
        any(v["profit_growth_pct"] < 0 for v in exp.values() if not math.isnan(v["profit_growth_pct"]))


def test_seasonality_and_quarterly_shares(cases):
    fd = cases["all"][0]
    matrix = T.seasonality_matrix(fd)
    assert matrix.shape == (12, 4) and not matrix.isna().any().any()
    q = T.quarterly_summary(fd)
    assert q.groupby("year")["share_of_year_pct"].sum().round(9).eq(100).all()
    partial = T.seasonality_matrix(cases["partial_months"][0])
    assert math.isnan(partial.loc["Mar", 2022]) and not math.isnan(partial.loc["Apr", 2022])


def test_empty_selection_has_zero_totals_and_nan_ratios(frame, domain):
    fd = apply_filters(frame, FilterSpec(states=("Wyoming",), subcategories=("Computers",),
                                         start_date=d("2021-01-01"), end_date=d("2021-01-01")), domain)
    k = compute_kpis(fd.visible)
    assert fd.is_empty and k.total_sales == 0 and k.total_orders == 0
    assert math.isnan(k.profit_margin_pct) and math.isnan(k.average_order_value)
    assert A.category_summary(fd.visible).empty and len(A.discount_band_summary(fd.visible)) == 4
    assert T.monthly_series(fd)["sales"].eq(0).all()
    assert A.discount_profit_correlation(fd.visible).status == "too_few_observations"
