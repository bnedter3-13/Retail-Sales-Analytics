"""Data contract of the synthetic dataset (schema version 1.0): columns, types, domains and validation.

``validate`` converts the all-text CSV columns into runtime types, checks every rule below and adds the
calendar columns derived from ``order_date``. It never drops, repairs or imputes rows: any violation
raises ``SchemaValidationError`` listing all failed checks.

Rules
-----
* header: exactly ``COLUMNS`` in this order;
* identifiers: ``order_id`` = ``ORD-`` + 6 digits; ``product_id`` = ``AA-AAA-999``; (order_id, order_line)
  unique; one product_id maps to one name, category and subcategory;
* dates: ``order_date`` is a valid ISO date ``YYYY-MM-DD``;
* domains: segment, region, state, category and subcategory from :mod:`retail_analytics.taxonomy`; the
  state belongs to the region and the subcategory to the category;
* order level: one order has one date, segment, region and state;
* numbers: finite; ``unit_price`` > 0; ``quantity`` whole and >= 1; 0 <= ``discount`` < 1; ``sales`` > 0;
  ``unit_cost`` >= 0;
* financial consistency: ``sales`` is unit_price × quantity × (1 − discount) rounded to cents (|difference|
  <= half a cent) and ``profit`` is sales − unit_cost × quantity with two cent roundings (|difference| <= 1 cent).
  Tolerances are independent of the rounding mode used by the producer.
"""

from __future__ import annotations

import calendar
import re

import numpy as np
import pandas as pd

from .errors import SchemaValidationError, ValidationIssue
from .taxonomy import SEGMENTS, STATE_TO_REGION, SUBCATEGORY_TO_CATEGORY

COLUMNS: tuple[str, ...] = (
    "order_id", "order_line", "order_date", "segment", "region", "state", "category", "subcategory",
    "product_id", "product_name", "unit_price", "quantity", "discount", "sales", "unit_cost", "profit",
)
TEXT_COLUMNS: tuple[str, ...] = ("order_id", "segment", "region", "state", "category", "subcategory",
                                 "product_id", "product_name")
DERIVED_COLUMNS: tuple[str, ...] = ("year_month", "order_year", "order_month", "quarter", "month_name")
#: Identifiers used only for counting distinct orders/products; never shown at line level.
INTERNAL_ID_COLUMNS: frozenset[str] = frozenset({"order_id", "order_line"})
MONTH_ABBR: tuple[str, ...] = tuple(calendar.month_abbr[1:])

SALES_TOLERANCE = 0.005 + 1e-9       # one rounding to cents
PROFIT_TOLERANCE = 0.010 + 1e-9      # two roundings to cents
_ORDER_ID = re.compile(r"ORD-\d{6}")
_PRODUCT_ID = re.compile(r"[A-Z]{2}-[A-Z]{3}-\d{3}")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_MAX_EXAMPLES = 5


def check_header(header: list[str]) -> None:
    if tuple(header) == COLUMNS:
        return
    issues = []
    dups = sorted({c for c in header if header.count(c) > 1})
    if dups:
        issues.append(ValidationIssue("duplicate_columns", ", ".join(dups), "column name(s) repeated", len(dups)))
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        issues.append(ValidationIssue("missing_columns", ", ".join(missing), "required column(s) missing", len(missing)))
    extra = [c for c in header if c not in COLUMNS]
    if extra:
        issues.append(ValidationIssue("unexpected_columns", f"{len(extra)} column(s)", "columns not in the contract",
                                      len(extra)))
    if not issues:
        issues.append(ValidationIssue("column_order", "header", "columns are not in the contract order"))
    raise SchemaValidationError(issues)


def _lines(mask: pd.Series) -> tuple[int, ...]:
    positions = np.flatnonzero(mask.to_numpy())[:_MAX_EXAMPLES]
    return tuple(int(p) + 2 for p in positions)


def _issue(issues: list, code: str, column: str, message: str, mask: pd.Series) -> None:
    n = int(mask.sum())
    if n:
        issues.append(ValidationIssue(code, column, message, count=n, example_lines=_lines(mask)))


def validate(raw: pd.DataFrame) -> pd.DataFrame:
    """Typed, validated frame with derived calendar columns; ``raw`` holds strings (``dtype=str``)."""
    check_header(list(raw.columns))
    issues: list[ValidationIssue] = []
    if raw.empty:
        raise SchemaValidationError([ValidationIssue("empty_dataset", "rows", "the dataset has no rows")])
    out = pd.DataFrame(index=raw.index)

    for col in TEXT_COLUMNS:
        values = raw[col].astype("str")
        _issue(issues, "missing_values", col, "empty value(s)", values.str.strip() == "")
        out[col] = values
    _issue(issues, "invalid_identifier", "order_id", "not of the form ORD-999999", ~out["order_id"].str.fullmatch(_ORDER_ID))
    _issue(issues, "invalid_identifier", "product_id", "not of the form AA-AAA-999",
           ~out["product_id"].str.fullmatch(_PRODUCT_ID))

    text = raw["order_date"].astype("str")
    order_date = pd.to_datetime(text.where(text.str.fullmatch(_ISO_DATE)), format="%Y-%m-%d", errors="coerce")
    _issue(issues, "invalid_dates", "order_date", "not a valid YYYY-MM-DD date", order_date.isna())
    out["order_date"] = order_date

    def number(col: str) -> pd.Series:
        values = pd.to_numeric(raw[col].astype("str").str.strip(), errors="coerce").astype("float64")
        _issue(issues, "invalid_numeric", col, "not a finite number", values.isna() | ~np.isfinite(values.fillna(0)))
        return values

    line = number("order_line")
    price, qty, disc = number("unit_price"), number("quantity"), number("discount")
    sales, cost, profit = number("sales"), number("unit_cost"), number("profit")
    for col, values in (("order_line", line), ("quantity", qty)):
        _issue(issues, "invalid_numeric", col, "must be a whole number", values.notna() & (values != np.floor(values)))
        _issue(issues, "out_of_range", col, "must be at least 1", values.notna() & (values < 1))
    _issue(issues, "out_of_range", "unit_price", "must be greater than 0", price.notna() & (price <= 0))
    _issue(issues, "out_of_range", "discount", "must be at least 0 and below 1", disc.notna() & ((disc < 0) | (disc >= 1)))
    _issue(issues, "out_of_range", "sales", "must be greater than 0", sales.notna() & (sales <= 0))
    _issue(issues, "out_of_range", "unit_cost", "must not be negative", cost.notna() & (cost < 0))

    ok = price.notna() & qty.notna() & disc.notna() & sales.notna() & cost.notna() & profit.notna()
    expected_sales = price * qty * (1.0 - disc)
    expected_profit = sales - cost * qty
    _issue(issues, "financial_inconsistency", "sales", "does not equal unit_price × quantity × (1 − discount)",
           ok & ((sales - expected_sales).abs() > SALES_TOLERANCE))
    _issue(issues, "financial_inconsistency", "profit", "does not equal sales − unit_cost × quantity",
           ok & ((profit - expected_profit).abs() > PROFIT_TOLERANCE))

    _issue(issues, "invalid_domain", "segment", f"value outside {list(SEGMENTS)}",
           (out["segment"] != "") & ~out["segment"].isin(SEGMENTS))
    _issue(issues, "invalid_domain", "state", "not a U.S. state or the District of Columbia",
           (out["state"] != "") & ~out["state"].isin(STATE_TO_REGION))
    _issue(issues, "inconsistent_values", "region", "does not match the state's region",
           out["state"].isin(STATE_TO_REGION) & (out["region"] != out["state"].map(STATE_TO_REGION)))
    _issue(issues, "invalid_domain", "subcategory", "not a known subcategory",
           (out["subcategory"] != "") & ~out["subcategory"].isin(SUBCATEGORY_TO_CATEGORY))
    _issue(issues, "inconsistent_values", "category", "does not match the subcategory's category",
           out["subcategory"].isin(SUBCATEGORY_TO_CATEGORY)
           & (out["category"] != out["subcategory"].map(SUBCATEGORY_TO_CATEGORY)))

    for attr in ("product_name", "category", "subcategory"):
        _issue(issues, "inconsistent_values", "product_id", f"one product_id has several {attr} values",
               out.groupby("product_id")[attr].transform("nunique") > 1)
    for attr in ("order_date", "segment", "region", "state"):
        _issue(issues, "inconsistent_values", "order_id", f"one order has several {attr} values",
               out.groupby("order_id")[attr].transform("nunique", dropna=False) > 1)
    _issue(issues, "duplicate_identifier", "order_line", "(order_id, order_line) is not unique",
           pd.Series(pd.MultiIndex.from_arrays([out["order_id"], line]).duplicated(keep=False), index=out.index))

    if issues:
        raise SchemaValidationError(issues)

    out["order_line"] = line.astype("int64")
    out["quantity"] = qty.astype("int64")
    out["unit_price"], out["discount"], out["sales"] = price, disc, sales
    out["unit_cost"], out["profit"] = cost, profit
    out = out[list(COLUMNS)]
    out["year_month"] = out["order_date"].dt.to_period("M")
    out["order_year"] = out["order_date"].dt.year.astype("int64")
    out["order_month"] = out["order_date"].dt.month.astype("int64")
    out["quarter"] = out["order_date"].dt.quarter.astype("int64")
    out["month_name"] = pd.Categorical([MONTH_ABBR[m - 1] for m in out["order_month"]],
                                       categories=list(MONTH_ABBR), ordered=True)
    return out
