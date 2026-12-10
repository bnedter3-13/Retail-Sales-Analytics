"""Display formatting (presentation only; never used in calculations).

Undefined values (NaN, None, ±inf) render as ``"N/A"``. Negative values use a true minus sign (U+2212).
Percent inputs are already in percent units (12.5 means 12.5 %); correlation coefficients are ratios.
"""

from __future__ import annotations

import datetime as dt
import math

import pandas as pd

NA = "N/A"
MINUS = "−"


def _undefined(value) -> bool:
    if value is None:
        return True
    try:
        return not math.isfinite(float(value))
    except (TypeError, ValueError):
        return True


def _signed(text: str, negative: bool) -> str:
    return f"{MINUS}{text}" if negative else text


def currency(value, decimals: int = 2) -> str:
    """$1,234.50 / −$87.25 / N/A."""
    if _undefined(value):
        return NA
    v = float(value)
    return _signed(f"${abs(v):,.{decimals}f}", v < 0 and round(abs(v), decimals) != 0)


def compact_currency(value) -> str:
    """$1.23M / $45.6K / −$7.8K / $512 — for labels where space is short."""
    if _undefined(value):
        return NA
    v = float(value)
    a = abs(v)
    if a >= 1e6:
        text = f"${a / 1e6:,.2f}M"
    elif a >= 1e3:
        text = f"${a / 1e3:,.1f}K"
    else:
        text = f"${a:,.0f}"
    return _signed(text, v < 0 and text != "$0")


def integer(value) -> str:
    if _undefined(value):
        return NA
    v = float(value)
    return _signed(f"{abs(int(round(v))):,}", v < 0 and round(v) != 0)


def percent(value, decimals: int = 2, signed: bool = False) -> str:
    """12.50% ; with ``signed`` (growth style): +4.20% / −1.75%."""
    if _undefined(value):
        return NA
    v = float(value)
    if round(abs(v), decimals) == 0:
        return f"{0:.{decimals}f}%"
    body = f"{abs(v):,.{decimals}f}%"
    if v < 0:
        return f"{MINUS}{body}"
    return f"+{body}" if signed else body


def coefficient(value, decimals: int = 4) -> str:
    """Correlation coefficient: −0.4321 / N/A."""
    if _undefined(value):
        return NA
    v = float(value)
    return _signed(f"{abs(v):.{decimals}f}", v < 0 and round(abs(v), decimals) != 0)


def month_label(period) -> str:
    """'Mar 2023' from a pandas Period / Timestamp / date."""
    if isinstance(period, pd.Period):
        period = period.to_timestamp()
    return pd.Timestamp(period).strftime("%b %Y")


def date_label(value: dt.date) -> str:
    """'5 Mar 2023'."""
    d = pd.Timestamp(value)
    return f"{d.day} {d.strftime('%b %Y')}"


def period_label(start: dt.date, end: dt.date) -> str:
    return f"{date_label(start)} – {date_label(end)}"


_MD_SPECIAL = str.maketrans({c: "\\" + c for c in "\\`*_{}[]<>()#+!|~"})


def markdown_cell(text) -> str:
    """Escape text for Markdown (pipes, emphasis, links, HTML); '$' is escaped separately by ``md``."""
    return str(text).translate(_MD_SPECIAL)
