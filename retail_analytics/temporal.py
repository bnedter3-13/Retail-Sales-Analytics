"""Monthly, annual, seasonal and quarterly aggregations with historical comparison context.

Two inputs of one :class:`~retail_analytics.filters.FilteredData` are kept apart:

* **Levels** (sales, profit, quantity, orders, lines, margin, AOV) come only from ``visible``; months
  before the selected start never enter selected-period totals.
* **Comparisons** (month-over-month, year-over-year, 3-month moving average, annual growth) use complete
  calendar months of ``context`` (same non-date filters, up to 12 months before the selected start, never
  after the selected end) and are attached to visible months only.

Month status comes from the selected bounds and the dataset's calendar coverage, not from row presence:
``complete``, ``partial_selected`` or ``unavailable``. Inside coverage a month without matching rows is a
genuine zero. A comparison needs a complete current period and a complete, available baseline; otherwise
it is NaN with a reason code. The dataset's first and last calendar months count as complete.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .filters import FilteredData
from .metrics import (INCOMPLETE_WINDOW, NAN, NO_PRIOR_PERIOD, NONPOSITIVE_BASELINE, OK, PARTIAL_PERIOD,
                      ZERO_BASELINE, safe_div)
from .schema import MONTH_ABBR

_ADDITIVE = ("sales", "profit", "quantity", "orders", "lines")


def _by_month(frame: pd.DataFrame, months: pd.PeriodIndex) -> pd.DataFrame:
    if frame.empty:
        out = pd.DataFrame(0, index=months, columns=list(_ADDITIVE), dtype="float64")
    else:
        key = frame["order_date"].dt.to_period("M").rename("year_month")
        out = frame.groupby(key).agg(sales=("sales", "sum"), profit=("profit", "sum"), quantity=("quantity", "sum"),
                                     orders=("order_id", "nunique"), lines=("sales", "size"))
        out = out.reindex(months, fill_value=0)
    out.index.name = "year_month"
    return out


def _context(fd: FilteredData) -> pd.DataFrame:
    """Comparison series from (selected start − 12 months) to the selected end; ``usable`` = month inside
    coverage and fully inside the context window. Unusable months are NaN (never 0)."""
    p = fd.period
    first = pd.Period(p.start_date, freq="M") - 12
    months = pd.period_range(first, pd.Period(p.end_date, freq="M"), freq="M")
    ctx = _by_month(fd.context, months)[["sales", "profit"]]
    available = months.isin(p.coverage_months)
    complete = np.array([m.start_time.date() >= p.context_start and m.end_time.date() <= p.end_date for m in months])
    ctx["usable"] = available & complete
    ctx["available"] = available
    ctx.loc[~ctx["usable"], ["sales", "profit"]] = NAN
    return ctx


def monthly_series(fd: FilteredData) -> pd.DataFrame:
    """One row per selected calendar month, chronological, with levels, the trailing 3-month sales moving
    average and MoM / YoY growth (sales: any non-zero baseline; profit: positive baseline only)."""
    p = fd.period
    months = p.months
    out = _by_month(fd.visible, months)
    out[["quantity", "orders", "lines"]] = out[["quantity", "orders", "lines"]].astype("int64")
    out["margin_pct"] = safe_div(out["profit"], out["sales"]) * 100
    out["aov"] = safe_div(out["sales"], out["orders"].astype("float64"))
    status = pd.Series([p.month_status(m) for m in months], index=months)
    out.insert(0, "month_status", status)
    out.insert(1, "has_records", out["lines"] > 0)
    complete = (status == "complete").to_numpy()

    ctx = _context(fd)
    usable = ctx["usable"]
    ma = ctx["sales"].rolling(3, min_periods=3).mean()
    window_ok = usable.astype(int).rolling(3, min_periods=3).sum() == 3

    def comparison(col: str, lag: int, profit_rule: bool):
        prev = ctx[col].shift(lag).reindex(months)
        prev_ok = usable.shift(lag, fill_value=False).reindex(months).to_numpy(dtype=bool)
        cur = out[col]
        change = (cur - prev).where(complete & prev_ok)
        base_ok = (prev > 0) if profit_rule else (prev != 0)
        pct = (change / prev.where(base_ok)) * 100
        reason = np.where(~complete, PARTIAL_PERIOD,
                 np.where(~prev_ok, NO_PRIOR_PERIOD,
                 np.where(base_ok.fillna(False).to_numpy(), OK, NONPOSITIVE_BASELINE if profit_rule else ZERO_BASELINE)))
        return change, pct.where(complete & prev_ok), pd.Series(reason, index=months, dtype="str")

    check = ctx["sales"].reindex(months)[complete]
    if not np.allclose(check.to_numpy(), out["sales"][complete].to_numpy(), rtol=0, atol=1e-6):
        raise AssertionError("visible and context monthly values diverge")

    out["sales_ma3"] = ma.reindex(months).where(complete)
    out["ma3_status"] = np.where(~complete, PARTIAL_PERIOD,
                                 np.where(window_ok.reindex(months).to_numpy(dtype=bool), OK, INCOMPLETE_WINDOW))
    _, out["sales_mom_pct"], out["sales_mom_status"] = comparison("sales", 1, False)
    _, out["sales_yoy_pct"], out["sales_yoy_status"] = comparison("sales", 12, False)
    out["profit_mom_change"], out["profit_mom_pct"], out["profit_mom_status"] = comparison("profit", 1, True)
    out["profit_yoy_change"], out["profit_yoy_pct"], out["profit_yoy_status"] = comparison("profit", 12, True)
    out["ma3_status"] = out["ma3_status"].astype("str")
    return out.reset_index()


def annual_summary(fd: FilteredData) -> pd.DataFrame:
    """One row per selected calendar year. Growth only for years completely inside the selection, against
    the previous calendar year when it is fully inside coverage and the comparison window."""
    p = fd.period
    years = list(range(p.start_date.year, p.end_date.year + 1))
    vis = fd.visible
    cols = {"sales": ("sales", "sum"), "profit": ("profit", "sum"), "quantity": ("quantity", "sum"),
            "orders": ("order_id", "nunique"), "lines": ("sales", "size")}
    out = (vis.groupby(vis["order_date"].dt.year.rename("order_year")).agg(**cols)
           if not vis.empty else pd.DataFrame(columns=list(cols)))
    out = out.reindex(years, fill_value=0)
    out.index.name = "order_year"
    out[["quantity", "orders", "lines"]] = out[["quantity", "orders", "lines"]].astype("int64")
    out[["sales", "profit"]] = out[["sales", "profit"]].astype("float64")
    out["margin_pct"] = safe_div(out["profit"], out["sales"]) * 100
    out["aov"] = safe_div(out["sales"], out["orders"].astype("float64"))
    complete = np.array([p.year_is_complete(y) for y in years])
    out.insert(0, "year_status", np.where(complete, "complete", "partial_selected"))

    ctx = fd.context
    ctx_year = (ctx.groupby(ctx["order_date"].dt.year)[["sales", "profit"]].sum()
                if not ctx.empty else pd.DataFrame(columns=["sales", "profit"], dtype="float64"))
    coverage = set(p.coverage_months)

    def prior_ok(year: int) -> bool:
        prev = year - 1
        months_in = all(pd.Period(f"{prev}-{m:02d}", freq="M") in coverage for m in range(1, 13))
        return months_in and pd.Timestamp(prev, 1, 1).date() >= p.context_start

    prev_sales, prev_profit, reason_s, reason_p = [], [], [], []
    for y, is_complete in zip(years, complete):
        ok = bool(is_complete) and prior_ok(y)
        ps = float(ctx_year["sales"].get(y - 1, 0.0)) if ok else NAN
        pp = float(ctx_year["profit"].get(y - 1, 0.0)) if ok else NAN
        prev_sales.append(ps)
        prev_profit.append(pp)
        base = PARTIAL_PERIOD if not is_complete else (NO_PRIOR_PERIOD if not ok else None)
        reason_s.append(base or (ZERO_BASELINE if ps == 0 else OK))
        reason_p.append(base or (NONPOSITIVE_BASELINE if pp <= 0 else OK))
    ps, pp = pd.Series(prev_sales, index=out.index), pd.Series(prev_profit, index=out.index)
    out["sales_growth_pct"] = safe_div(out["sales"] - ps, ps) * 100
    out["sales_growth_status"] = reason_s
    out["profit_change"] = out["profit"] - pp
    out["profit_growth_pct"] = safe_div(out["profit"] - pp, pp.where(pp > 0)) * 100
    out["profit_growth_status"] = reason_p
    return out.reset_index()


def seasonality_long(fd: FilteredData) -> pd.DataFrame:
    """One row per selected month with ``share_of_year_pct`` for completely selected years only."""
    m = monthly_series(fd)
    out = pd.DataFrame({"year": m["year_month"].dt.year.astype("int64"), "month": m["year_month"].dt.month.astype("int64"),
                        "sales": m["sales"], "profit": m["profit"], "month_status": m["month_status"]})
    out.insert(2, "month_name", pd.Categorical([MONTH_ABBR[i - 1] for i in out["month"]], categories=list(MONTH_ABBR),
                                              ordered=True))
    year_total = out.groupby("year")["sales"].transform("sum")
    complete_year = out["year"].map(lambda y: fd.period.year_is_complete(int(y)))
    out["share_of_selected_pct"] = safe_div(out["sales"], year_total) * 100
    out["share_of_year_pct"] = out["share_of_selected_pct"].where(complete_year)
    return out


def seasonality_matrix(fd: FilteredData, value: str = "sales", complete_only: bool = True) -> pd.DataFrame:
    """Month (Jan→Dec rows) × year matrix; unselected (and, by default, partial) months are NaN."""
    long = seasonality_long(fd)
    if complete_only:
        long = long[long["month_status"] == "complete"]
    years = list(range(fd.period.start_date.year, fd.period.end_date.year + 1))
    mat = long.pivot(index="month", columns="year", values=value) if not long.empty else pd.DataFrame()
    mat = mat.reindex(index=range(1, 13), columns=years)
    mat.index = pd.CategoricalIndex(MONTH_ABBR, categories=list(MONTH_ABBR), ordered=True, name="month")
    mat.columns.name = "year"
    return mat


def quarterly_summary(fd: FilteredData) -> pd.DataFrame:
    """Year, quarter, levels, ``quarter_status`` (complete only if all three months are) and
    ``share_of_year_pct`` (completely selected years only)."""
    m = monthly_series(fd)
    m = m.assign(year=m["year_month"].dt.year.astype("int64"), quarter=m["year_month"].dt.quarter.astype("int64"))
    vis = fd.visible
    if vis.empty:
        orders = pd.Series(dtype="int64")
    else:
        orders = vis.groupby([vis["order_date"].dt.year.rename("year"),
                              vis["order_date"].dt.quarter.rename("quarter")])["order_id"].nunique()
    g = m.groupby(["year", "quarter"])
    out = g[["sales", "profit", "quantity", "lines"]].sum()
    out["orders"] = orders.reindex(out.index, fill_value=0).astype("int64")
    out["months_complete"] = g["month_status"].agg(lambda s: int((s == "complete").sum()))
    out = out.reset_index()
    out["quarter_status"] = np.where(out["months_complete"] == 3, "complete", "partial_selected")
    out["margin_pct"] = safe_div(out["profit"], out["sales"]) * 100
    year_total = out.groupby("year")["sales"].transform("sum")
    complete_year = out["year"].map(lambda y: fd.period.year_is_complete(int(y)))
    out["share_of_year_pct"] = (safe_div(out["sales"], year_total) * 100).where(complete_year)
    return out[["year", "quarter", "quarter_status", "sales", "profit", "quantity", "orders", "lines", "margin_pct",
                "share_of_year_pct"]]
