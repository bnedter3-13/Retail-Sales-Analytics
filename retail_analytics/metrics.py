"""Core metrics: KPIs, safe division, growth reasons and correlations.

Undefined numeric results are ``NaN``, never 0 and never ±infinity. Values keep full precision;
formatting belongs to the presentation layer.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .errors import AnalysisInputError

NAN = float("nan")

OK = "ok"
NO_PRIOR_PERIOD = "no_prior_period"            # comparison period outside the data coverage
ZERO_BASELINE = "zero_baseline"                # comparison value is exactly 0
NONPOSITIVE_BASELINE = "nonpositive_baseline"  # profit baseline <= 0: a percentage is not meaningful
PARTIAL_PERIOD = "partial_period"              # current or comparison period only partly selected
INCOMPLETE_WINDOW = "incomplete_window"        # moving-average window lacks an available month


def safe_div(numerator, denominator):
    """Divide; a zero or missing denominator gives NaN (scalars and Series)."""
    if isinstance(denominator, (pd.Series, pd.DataFrame)):
        return numerator / denominator.where(denominator != 0)
    if denominator is None or denominator == 0 or (isinstance(denominator, float) and math.isnan(denominator)):
        return NAN
    return numerator / denominator


@dataclass(frozen=True)
class KPIResult:
    """The six primary KPIs (plus the line count) of one filter context."""

    total_sales: float
    total_profit: float
    total_orders: int
    total_quantity: int
    transaction_lines: int
    profit_margin_pct: float      # NaN when total_sales == 0
    average_order_value: float    # NaN when total_orders == 0

    def as_dict(self) -> dict[str, float | int]:
        return asdict(self)


def compute_kpis(frame: pd.DataFrame) -> KPIResult:
    """KPIs of the given (visible) rows: ratios are ratios of sums; orders are distinct order IDs."""
    sales = float(frame["sales"].sum())
    profit = float(frame["profit"].sum())
    orders = int(frame["order_id"].nunique())
    quantity = int(frame["quantity"].sum())
    return KPIResult(
        total_sales=sales, total_profit=profit, total_orders=orders, total_quantity=quantity,
        transaction_lines=int(len(frame)),
        profit_margin_pct=float(profit / sales * 100) if sales != 0 else NAN,
        average_order_value=float(sales / orders) if orders != 0 else NAN,
    )


def rank_average(values: np.ndarray) -> np.ndarray:
    """Average (1-based) ranks; tied values share the mean of their positions."""
    return pd.Series(np.asarray(values, dtype="float64")).rank(method="average").to_numpy()


def _paired(x, y, invalid: str) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(x, dtype="float64")
    y = np.asarray(y, dtype="float64")
    if x.shape != y.shape or x.ndim != 1:
        raise AnalysisInputError("Correlation inputs must be two one-dimensional sequences of equal length.")
    valid = np.isfinite(x) & np.isfinite(y)
    if not valid.all():
        if invalid == "raise":
            raise AnalysisInputError(f"{int((~valid).sum())} observation pair(s) contain missing or non-finite values.")
        if invalid != "omit":
            raise AnalysisInputError("`invalid` must be 'raise' or 'omit'.")
        x, y = x[valid], y[valid]
    return x, y


def _pearson_arrays(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 2 or x.min() == x.max() or y.min() == y.max():
        return NAN
    dx, dy = x - x.mean(), y - y.mean()
    r = float(np.dot(dx, dy)) / math.sqrt(float(np.dot(dx, dx)) * float(np.dot(dy, dy)))
    if not math.isfinite(r) or abs(r) > 1 + 1e-12:
        raise ArithmeticError(f"Correlation outside [-1, 1]: {r!r}")
    return max(-1.0, min(1.0, r))


def pearson(x, y, *, invalid: str = "raise") -> float:
    """Pearson correlation; NaN with fewer than 2 pairs or a constant variable."""
    return _pearson_arrays(*_paired(x, y, invalid))


def spearman(x, y, *, invalid: str = "raise") -> float:
    """Spearman correlation = Pearson correlation of average ranks (no SciPy)."""
    x, y = _paired(x, y, invalid)
    if len(x) < 2:
        return NAN
    return _pearson_arrays(rank_average(x), rank_average(y))
