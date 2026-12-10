"""Deterministic, filter-aware observations built from analytical outputs (no language model and no new
calculation beyond selecting maxima/minima). An observation is produced only when its metrics are defined;
ties list all tied labels; wording is descriptive, never causal or predictive. Because the data is
synthetic, observations describe the simulated dataset, not a real business."""

from __future__ import annotations

import math

import pandas as pd

from .formatting import currency, month_label, percent
from .metrics import KPIResult


def _tied(frame: pd.DataFrame, value_col: str, label_col: str, largest: bool) -> tuple[list[str], float]:
    vals = frame[value_col]
    target = vals.max() if largest else vals.min()
    return sorted(str(v) for v in frame.loc[vals == target, label_col]), float(target)


def _join(labels: list[str]) -> str:
    return labels[0] if len(labels) == 1 else " and ".join([", ".join(labels[:-1]), labels[-1]]) + " (tie)"


def overview_insights(kpis: KPIResult, monthly: pd.DataFrame, categories: pd.DataFrame) -> list[str]:
    """Up to four short sentences for the current selection."""
    out: list[str] = []
    if kpis.transaction_lines == 0:
        return out
    if not math.isnan(kpis.profit_margin_pct):
        out.append(f"The selection shows {currency(kpis.total_profit)} profit on {currency(kpis.total_sales)} "
                   f"sales, a profit margin of {percent(kpis.profit_margin_pct)}.")
    complete = monthly[(monthly["month_status"] == "complete") & monthly["has_records"]]
    if not complete.empty:
        labels, value = _tied(complete.assign(label=complete["year_month"].map(month_label)), "sales", "label", True)
        out.append(f"Highest-sales month: {_join(labels)} with {currency(value)}"
                   + (" (among fully selected months)." if (monthly["month_status"] != "complete").any() else "."))
    if len(categories) >= 2:
        hi, hv = _tied(categories, "profit", "category", True)
        lo, lv = _tied(categories, "profit", "category", False)
        out.append(f"Highest-profit category: {_join(hi)} ({currency(hv)}); lowest: {_join(lo)} ({currency(lv)}).")
    elif len(categories) == 1:
        c = categories.iloc[0]
        out.append(f"Only {c['category']} is in the selection: profit {currency(c['profit'])}, "
                   f"margin {percent(c['margin_pct'])}.")
    loss_months = int((complete["profit"] < 0).sum()) if not complete.empty else 0
    if loss_months:
        out.append(f"{loss_months} fully selected month(s) recorded a loss.")
    return out
