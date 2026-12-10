"""Group aggregations of the visible data: categories, geography, segments, discounts and products.

Every function takes the *visible* frame and returns a new DataFrame with a fixed column order. Measures
are raw numbers, ratios are ratios of sums, undefined values are NaN, and order identifiers never appear in
outputs. An empty input returns the same columns with zero rows (or zero-filled rows for fixed domains such
as discount bands).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .errors import AnalysisConfigError, AnalysisInputError
from .metrics import NAN, pearson, safe_div, spearman
from .taxonomy import DISCOUNT_BANDS, STATE_CODES

MEASURES: tuple[str, ...] = ("sales", "profit", "quantity", "orders", "lines", "margin_pct", "aov")
_DTYPES = ("float64", "float64", "int64", "int64", "int64", "float64", "float64")


def summarize(frame: pd.DataFrame, by: str | list[str]) -> pd.DataFrame:
    """Standard measures per group. ``orders`` = distinct order IDs within each group (not additive across
    groups); ``margin_pct`` = sum(profit) / sum(sales) × 100; ``aov`` = sum(sales) / orders."""
    keys = [by] if isinstance(by, str) else list(by)
    if frame.empty:
        out = pd.DataFrame({k: pd.Series(dtype=frame[k].dtype if k in frame else "str") for k in keys})
        for m, dtype in zip(MEASURES, _DTYPES):
            out[m] = pd.Series(dtype=dtype)
        return out
    out = frame.groupby(keys, observed=True, sort=True).agg(
        sales=("sales", "sum"), profit=("profit", "sum"), quantity=("quantity", "sum"),
        orders=("order_id", "nunique"), lines=("sales", "size")).reset_index()
    out["margin_pct"] = safe_div(out["profit"], out["sales"]) * 100
    out["aov"] = safe_div(out["sales"], out["orders"])
    out[["quantity", "orders", "lines"]] = out[["quantity", "orders", "lines"]].astype("int64")
    return out[keys + list(MEASURES)]


def _add_shares_and_ranks(out: pd.DataFrame, key: str | list[str]) -> pd.DataFrame:
    """Contribution shares and deterministic ranks (ties broken by key ascending). ``profit_share_pct`` is
    defined only when total profit > 0; loss-making groups then have negative shares."""
    keys = [key] if isinstance(key, str) else list(key)
    total_sales, total_profit = out["sales"].sum(), out["profit"].sum()
    out["sales_share_pct"] = safe_div(out["sales"], total_sales) * 100 if total_sales else NAN
    out["profit_share_pct"] = out["profit"] / total_profit * 100 if total_profit > 0 else NAN
    for measure in ("sales", "profit"):
        order = out.sort_values([measure] + keys, ascending=[False] + [True] * len(keys), kind="mergesort").index
        out.loc[order, f"{measure}_rank"] = np.arange(1, len(out) + 1)
    out[["sales_rank", "profit_rank"]] = out[["sales_rank", "profit_rank"]].astype("int64")
    return out.sort_values(["sales_rank"], kind="mergesort").reset_index(drop=True)


def category_summary(frame: pd.DataFrame) -> pd.DataFrame:
    return _add_shares_and_ranks(summarize(frame, "category"), "category")


def subcategory_summary(frame: pd.DataFrame) -> pd.DataFrame:
    return _add_shares_and_ranks(summarize(frame, ["category", "subcategory"]), ["category", "subcategory"])


def region_summary(frame: pd.DataFrame) -> pd.DataFrame:
    return _add_shares_and_ranks(summarize(frame, "region"), "region")


def segment_summary(frame: pd.DataFrame) -> pd.DataFrame:
    return _add_shares_and_ranks(summarize(frame, "segment"), "segment")


def state_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Per-state measures with USPS ``state_code`` and ``loss_making`` (profit < 0), states with records
    only; ranks by sales and profit (ties broken by state name)."""
    out = summarize(frame, ["region", "state"])
    out["state_code"] = out["state"].map(STATE_CODES)
    if out["state_code"].isna().any():
        raise AnalysisInputError("A state has no USPS code mapping.")
    out["loss_making"] = out["profit"] < 0
    out = _add_shares_and_ranks(out, "state")
    return out[["region", "state", "state_code", *MEASURES, "loss_making", "sales_share_pct", "profit_share_pct",
                "sales_rank", "profit_rank"]]


# --------------------------------------------------------------------------- discounts
def assign_discount_band(discount: pd.Series) -> pd.Series:
    """Bands: 0 | (0, 10 %] | (10 %, 25 %] | above 25 %. Invalid values raise."""
    d = pd.to_numeric(discount, errors="coerce").astype("float64")
    invalid = ~np.isfinite(d) | (d < 0) | (d >= 1)
    if invalid.any():
        raise AnalysisInputError(f"{int(invalid.sum())} discount value(s) are missing, non-finite or outside 0–1.")
    eps = 1e-9   # discount levels are stored with two decimals; compare with a tiny tolerance
    conditions = [d <= eps, (d > eps) & (d <= 0.10 + eps), (d > 0.10 + eps) & (d <= 0.25 + eps), d > 0.25 + eps]
    labels = np.select(conditions, DISCOUNT_BANDS, default="")
    return pd.Series(pd.Categorical(labels, categories=list(DISCOUNT_BANDS), ordered=True), index=discount.index,
                     name="discount_band")


def _loss_columns(frame: pd.DataFrame, by, out: pd.DataFrame) -> pd.DataFrame:
    keys = [by] if isinstance(by, str) else list(by)
    if frame.empty:
        out["loss_lines"] = np.zeros(len(out), dtype="int64")
    else:
        losses = (frame.assign(_loss=frame["profit"] < 0)
                  .groupby(keys, observed=True)["_loss"].sum().rename("loss_lines").reset_index())
        out = out.merge(losses, on=keys, how="left")
        out["loss_lines"] = out["loss_lines"].fillna(0).astype("int64")
    out["loss_line_pct"] = safe_div(out["loss_lines"].astype("float64"), out["lines"]) * 100
    return out


def discount_band_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """All four bands in order (empty bands: zero totals, NaN ratios)."""
    banded = frame.assign(discount_band=assign_discount_band(frame["discount"]))
    out = summarize(banded, "discount_band")
    full = pd.DataFrame({"discount_band": pd.Categorical(DISCOUNT_BANDS, categories=list(DISCOUNT_BANDS), ordered=True)})
    out = full.merge(out, on="discount_band", how="left") if not out.empty else full.assign(**{m: np.nan for m in MEASURES})
    for m in ("sales", "profit"):
        out[m] = out[m].fillna(0.0)
    for m in ("quantity", "orders", "lines"):
        out[m] = out[m].fillna(0).astype("int64")
    out = _loss_columns(banded, "discount_band", out)
    return out[["discount_band", *MEASURES, "loss_lines", "loss_line_pct"]]


def discount_level_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Per distinct discount level, with the loss-line rate."""
    out = _loss_columns(frame, "discount", summarize(frame, "discount"))
    return out[["discount", *MEASURES, "loss_lines", "loss_line_pct"]]


@dataclass(frozen=True)
class DiscountCorrelation:
    """Association (not causation) between line discount and line profit."""

    pearson: float
    spearman: float
    observations: int
    distinct_discounts: int
    status: str            # "ok" | "too_few_observations" | "constant_variable"


def discount_profit_correlation(frame: pd.DataFrame) -> DiscountCorrelation:
    x, y = frame["discount"].to_numpy("float64"), frame["profit"].to_numpy("float64")
    n = len(frame)
    if n < 2:
        status = "too_few_observations"
    elif np.unique(x).size < 2 or np.unique(y).size < 2:
        status = "constant_variable"
    else:
        status = "ok"
    return DiscountCorrelation(pearson=pearson(x, y), spearman=spearman(x, y), observations=n,
                               distinct_discounts=int(np.unique(x).size), status=status)


# --------------------------------------------------------------------------- products
PRODUCT_COLUMNS = ("product_id", "product_name", "category", "subcategory", *MEASURES, "loss_making")


def product_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per product (``product_id``; the data contract guarantees one name and subcategory per ID)."""
    out = summarize(frame, ["product_id", "product_name", "category", "subcategory"])
    out["loss_making"] = out["profit"] < 0
    return out[list(PRODUCT_COLUMNS)]


def product_rankings(frame: pd.DataFrame, n: int = 10, metric: str = "profit") -> pd.DataFrame:
    """Top-n and bottom-n products by ``metric``; ties broken by product_id ascending. With fewer than n
    products every product appears in both lists. No minimum-volume exclusion is applied."""
    if not isinstance(n, (int, np.integer)) or isinstance(n, bool) or n <= 0:
        raise AnalysisConfigError("`n` must be a positive integer.")
    if metric not in ("profit", "sales", "quantity", "margin_pct"):
        raise AnalysisConfigError("`metric` must be one of profit, sales, quantity, margin_pct.")
    products = product_summary(frame)
    top = products.sort_values([metric, "product_id"], ascending=[False, True], kind="mergesort",
                               na_position="last").head(n)
    bottom = products.sort_values([metric, "product_id"], ascending=[True, True], kind="mergesort",
                                  na_position="last").head(n)
    out = pd.concat([top.assign(rank_group="top", rank=np.arange(1, len(top) + 1)),
                     bottom.assign(rank_group="bottom", rank=np.arange(1, len(bottom) + 1))], ignore_index=True)
    out["rank"] = out["rank"].astype("int64")
    return out[["rank_group", "rank", *PRODUCT_COLUMNS]]
