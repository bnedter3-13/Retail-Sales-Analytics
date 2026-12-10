"""Independent reference calculations for the tests.

Pure standard-library Python (``csv``, ``math``, ``datetime``): no pandas, NumPy or code from
``retail_analytics``. Expected values in the tests come from here, never from the functions under test.
Sums use ``math.fsum`` (correctly rounded), so comparisons can use tight tolerances.
"""

from __future__ import annotations

import csv
import datetime as dt
import math
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "demo" / "synthetic_retail_sales.csv"
FIELDS = {"regions": "region", "states": "state", "categories": "category", "subcategories": "subcategory",
          "segments": "segment"}


def load_rows(path: Path = DATA) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            rows.append({**r, "date": dt.date.fromisoformat(r["order_date"]), "sales": float(r["sales"]),
                         "profit": float(r["profit"]), "quantity": int(r["quantity"]), "discount": float(r["discount"]),
                         "unit_price": float(r["unit_price"]), "unit_cost": float(r["unit_cost"])})
    return rows


def month_end(year: int, month: int) -> dt.date:
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)


def coverage(rows: list[dict]) -> tuple[dt.date, dt.date]:
    first, last = min(r["date"] for r in rows), max(r["date"] for r in rows)
    return dt.date(first.year, first.month, 1), month_end(last.year, last.month)


def dims_match(r: dict, spec: dict) -> bool:
    return all(not spec.get(k) or r[col] in spec[k] for k, col in FIELDS.items())


def select(rows: list[dict], spec: dict) -> list[dict]:
    start, end = spec.get("start"), spec.get("end")
    return [r for r in rows if dims_match(r, spec) and (start is None or r["date"] >= start)
            and (end is None or r["date"] <= end)]


def kpis(rows: list[dict]) -> dict:
    sales = math.fsum(r["sales"] for r in rows)
    profit = math.fsum(r["profit"] for r in rows)
    orders = len({r["order_id"] for r in rows})
    return {"total_sales": sales, "total_profit": profit, "total_orders": orders,
            "total_quantity": sum(r["quantity"] for r in rows), "transaction_lines": len(rows),
            "profit_margin_pct": profit / sales * 100 if sales else math.nan,
            "average_order_value": sales / orders if orders else math.nan}


def group(rows: list[dict], key) -> dict:
    acc = defaultdict(lambda: {"sales": [], "profit": [], "quantity": 0, "orders": set(), "lines": 0, "loss": 0})
    for r in rows:
        g = acc[key(r)]
        g["sales"].append(r["sales"])
        g["profit"].append(r["profit"])
        g["quantity"] += r["quantity"]
        g["orders"].add(r["order_id"])
        g["lines"] += 1
        g["loss"] += r["profit"] < 0
    out = {}
    for k, g in acc.items():
        s, p = math.fsum(g["sales"]), math.fsum(g["profit"])
        out[k] = {"sales": s, "profit": p, "quantity": g["quantity"], "orders": len(g["orders"]), "lines": g["lines"],
                  "margin_pct": p / s * 100 if s else math.nan, "aov": s / len(g["orders"]), "loss_lines": g["loss"]}
    return out


def discount_band(d: float) -> str:
    if d == 0:
        return "No discount"
    if d <= 0.10 + 1e-9:
        return "Low (>0–10%)"
    if d <= 0.25 + 1e-9:
        return "Medium (>10–25%)"
    return "High (>25%)"


def average_ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def pearson(x: list[float], y: list[float]) -> float:
    n = len(x)
    if n < 2 or min(x) == max(x) or min(y) == max(y):
        return math.nan
    mx, my = math.fsum(x) / n, math.fsum(y) / n
    sxy = math.fsum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = math.fsum((a - mx) ** 2 for a in x)
    syy = math.fsum((b - my) ** 2 for b in y)
    return sxy / math.sqrt(sxx * syy)


def spearman(x: list[float], y: list[float]) -> float:
    if len(x) < 2:
        return math.nan
    return pearson(average_ranks(x), average_ranks(y))


def months_between(start: dt.date, end: dt.date) -> list[tuple[int, int]]:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def shift(ym: tuple[int, int], k: int) -> tuple[int, int]:
    idx = ym[0] * 12 + ym[1] - 1 - k
    return idx // 12, idx % 12 + 1


def monthly_reference(rows: list[dict], spec: dict) -> list[dict]:
    """Expected monthly levels and comparisons for a selection (see the temporal module's rules)."""
    cov_start, cov_end = coverage(rows)
    start, end = spec.get("start") or cov_start, spec.get("end") or cov_end
    dim_rows = [r for r in rows if dims_match(r, spec)]
    full = defaultdict(lambda: [[], []])           # full calendar months (dimension filters only)
    for r in dim_rows:
        full[(r["date"].year, r["date"].month)][0].append(r["sales"])
        full[(r["date"].year, r["date"].month)][1].append(r["profit"])
    vis = defaultdict(lambda: [[], []])
    for r in select(rows, {**spec, "start": start, "end": end}):
        vis[(r["date"].year, r["date"].month)][0].append(r["sales"])
        vis[(r["date"].year, r["date"].month)][1].append(r["profit"])
    cov = set(months_between(cov_start, cov_end))
    ctx_first = max(shift((start.year, start.month), 12), (cov_start.year, cov_start.month))

    def usable(ym):
        return ym in cov and ym >= ctx_first and month_end(*ym) <= end

    def fs(ym, i):
        return math.fsum(full[ym][i])

    out = []
    for ym in months_between(start, end):
        complete = dt.date(ym[0], ym[1], 1) >= start and month_end(*ym) <= end
        s, p = math.fsum(vis[ym][0]), math.fsum(vis[ym][1])
        rec = {"ym": ym, "complete": complete, "sales": s, "profit": p}
        for name, lag in (("mom", 1), ("yoy", 12)):
            prev = shift(ym, lag)
            ok = complete and usable(prev)
            ps, pp = (fs(prev, 0), fs(prev, 1)) if ok else (math.nan, math.nan)
            rec[f"sales_{name}_pct"] = (s - ps) / ps * 100 if ok and ps != 0 else math.nan
            rec[f"profit_{name}_pct"] = (p - pp) / pp * 100 if ok and pp > 0 else math.nan
        window = [shift(ym, k) for k in (2, 1, 0)]
        rec["sales_ma3"] = (math.fsum(fs(w, 0) for w in window) / 3
                            if complete and all(usable(w) for w in window) else math.nan)
        out.append(rec)
    return out


def annual_reference(rows: list[dict], spec: dict) -> dict[int, dict]:
    cov_start, cov_end = coverage(rows)
    start, end = spec.get("start") or cov_start, spec.get("end") or cov_end
    dim_rows = [r for r in rows if dims_match(r, spec)]
    vis = select(rows, {**spec, "start": start, "end": end})
    ctx_first = max(shift((start.year, start.month), 12), (cov_start.year, cov_start.month))
    out = {}
    for y in range(start.year, end.year + 1):
        s = math.fsum(r["sales"] for r in vis if r["date"].year == y)
        p = math.fsum(r["profit"] for r in vis if r["date"].year == y)
        complete = start <= dt.date(y, 1, 1) and dt.date(y, 12, 31) <= end
        prev_ok = complete and cov_start <= dt.date(y - 1, 1, 1) and dt.date(y - 1, 12, 31) <= cov_end \
            and (y - 1, 1) >= ctx_first
        ps = math.fsum(r["sales"] for r in dim_rows if r["date"].year == y - 1) if prev_ok else math.nan
        pp = math.fsum(r["profit"] for r in dim_rows if r["date"].year == y - 1) if prev_ok else math.nan
        out[y] = {"sales": s, "profit": p, "complete": complete,
                  "sales_growth_pct": (s - ps) / ps * 100 if prev_ok and ps != 0 else math.nan,
                  "profit_growth_pct": (p - pp) / pp * 100 if prev_ok and pp > 0 else math.nan}
    return out
