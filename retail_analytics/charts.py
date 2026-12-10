"""Plotly figure builders (visualization layer; no Streamlit and no business calculations).

Every builder consumes an output of the analytical API and only selects columns from it. The one
line-level chart, :func:`discount_profit_scatter`, receives two plain numeric arrays and nothing else.

Encoding: blue = sales / profit / gain; red **with hatching** = loss or decline; orange dashed = 3-month
moving average; grey ``×`` = value not available (never drawn as 0); diverging scales are red–neutral–blue
centred at 0. Figures carry aggregates only (no identifiers) and need no external resources: there is no
map geometry, tile service or web font.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.colors import sample_colorscale, unlabel_rgb
from plotly.subplots import make_subplots

from .formatting import compact_currency, percent

BLUE = "#2563EB"
LIGHT_BLUE = "#93C5FD"
RED = "#B91C1C"
ORANGE = "#EA580C"
NEUTRAL = "#64748B"
NAVY = "#14243A"
MUTED = "#64748B"
GRID = "#E2E8F0"
LOSS_PATTERN = "/"
DIVERGING = [[0.0, RED], [0.5, "#F1F5F9"], [1.0, BLUE]]
SEQUENTIAL = [[0.0, "#EFF6FF"], [1.0, "#1E3A8A"]]
# d3 currency formats put the sign before the symbol ("−$2k"); sub-dollar tick spacings use plain cents.
MONEY_TICKS = dict(tickformat="$~s", tickformatstops=[dict(dtickrange=[None, 1], value="$,.2f"),
                                                      dict(dtickrange=[1, None], value="$~s")])
TREEMAP_MIN_TEXT_PX = 11
PLOTLY_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["toImage", "sendDataToCloud"]}
FONT = "Source Sans Pro, -apple-system, Segoe UI, Arial, sans-serif"   # local system fonts only

STATUS_TEXT = {
    "ok": "available", "no_prior_period": "no comparison period in the data",
    "zero_baseline": "comparison value is 0", "nonpositive_baseline": "comparison profit ≤ 0",
    "partial_period": "partially selected month", "incomplete_window": "fewer than 3 available months",
}


def _two_line_title(title: str) -> tuple[str, bool]:
    """Move a title's parenthetical to a smaller second line so narrow columns do not clip it."""
    if "<br>" in title or " (" not in title:
        return title, False
    main, rest = title.split(" (", 1)
    return f"{main}<br><span style='font-size:12px'>({rest}</span>", True


def _layout(fig: go.Figure, title: str, height: int = 380, **kw) -> go.Figure:
    title, two_lines = _two_line_title(title)
    if two_lines:
        margin = dict(kw.get("margin") or dict(t=60, l=10, r=10, b=10))
        margin["t"] = max(margin.get("t", 60), 80)
        kw["margin"] = margin
    settings = dict(
        title=dict(text=title, x=0.0, xanchor="left", font=dict(size=16, color=NAVY), yref="container", y=1.0,
                   yanchor="top", pad=dict(t=10 + 8 * title.count("<br>"))),
        template="plotly_white", height=height, separators=".,",
        font=dict(family=FONT, size=13, color=NAVY), margin=dict(t=60, l=10, r=10, b=10),
        hoverlabel=dict(bgcolor="white", font_size=13),
        legend=dict(orientation="h", yanchor="top", y=-0.12, xanchor="left", x=0.0))
    settings.update(kw)
    fig.update_layout(**settings)
    return fig


def empty_figure(message: str = "No data for the current filters.", title: str = "") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False,
                       font=dict(size=15, color=MUTED))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _layout(fig, title, height=260)


def _sign_colors(values) -> tuple[list[str], list[str]]:
    vals = [float(v) for v in values]
    return ([RED if v < 0 else (NEUTRAL if v == 0 else BLUE) for v in vals],
            [LOSS_PATTERN if v < 0 else "" for v in vals])


def _sign_word(values) -> list[str]:
    return ["loss" if v < 0 else ("zero" if v == 0 else "profit") for v in values]


def _months(series: pd.Series) -> list:
    return [p.to_timestamp() for p in series]


def _time_axis(fig: go.Figure, x: list) -> None:
    if not x:
        return
    lo, hi = min(x) - pd.Timedelta(days=35), max(x) + pd.Timedelta(days=35)
    span = (max(x).year - min(x).year) * 12 + max(x).month - min(x).month + 1
    dtick = "M12" if span > 36 else ("M6" if span > 12 else ("M3" if span > 6 else "M1"))
    fig.update_xaxes(title=None, tickformat="%Y" if dtick == "M12" else "%b %Y", tickangle=0, dtick=dtick,
                     range=[lo, hi], showgrid=False)


def _luminance(rgb) -> float:
    def ch(v):
        v = v / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def _readable_text_colour(fill: str) -> str:
    lum = _luminance(unlabel_rgb(fill))
    return "#000000" if (lum + 0.05) / 0.05 >= 1.05 / (lum + 0.05) else "#FFFFFF"


def _short(label: str, limit: int = 34) -> str:
    return label if len(label) <= limit else label[: limit - 1] + "…"


def _usd_text(v) -> str:
    return compact_currency(v).replace("$", "&#36;")   # '$' would otherwise start Plotly LaTeX


# --------------------------------------------------------------------------- time series
def monthly_sales_trend(monthly: pd.DataFrame) -> go.Figure:
    """Monthly sales and the trailing 3-month moving average (``temporal.monthly_series``)."""
    if monthly.empty:
        return empty_figure(title="Monthly sales")
    x = _months(monthly["year_month"])
    partial = (monthly["month_status"] != "complete").to_numpy()
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x, y=monthly["sales"].tolist(), mode="lines+markers", name="Sales", line=dict(color=BLUE, width=2),
        marker=dict(size=6, color=BLUE, symbol=["circle-open" if p else "circle" for p in partial]),
        customdata=[["partial month" if p else "complete month"] for p in partial],
        hovertemplate="%{x|%b %Y}<br>Sales: %{y:$,.2f}<br>%{customdata[0]}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=x, y=monthly["sales_ma3"].tolist(), mode="lines", name="3-month moving average",
        line=dict(color=ORANGE, width=2, dash="dash"), connectgaps=False,
        hovertemplate="%{x|%b %Y}<br>3-month average: %{y:$,.2f}<extra></extra>"))
    fig.update_yaxes(title="Sales (USD)", **MONEY_TICKS, rangemode="tozero", gridcolor=GRID)
    _time_axis(fig, x)
    return _layout(fig, "Monthly sales (with 3-month moving average)")


def monthly_profit_trend(monthly: pd.DataFrame) -> go.Figure:
    if monthly.empty:
        return empty_figure(title="Monthly profit")
    colors, patterns = _sign_colors(monthly["profit"])
    fig = go.Figure(go.Bar(
        x=_months(monthly["year_month"]), y=monthly["profit"].tolist(), name="Profit",
        marker=dict(color=colors, pattern=dict(shape=patterns, fgcolor="white", size=6)),
        customdata=[[w] for w in _sign_word(monthly["profit"])],
        hovertemplate="%{x|%b %Y}<br>Profit: %{y:$,.2f} (%{customdata[0]})<extra></extra>"))
    fig.add_hline(y=0, line=dict(color=NAVY, width=1))
    fig.update_yaxes(title="Profit (USD)", **MONEY_TICKS, gridcolor=GRID)
    _time_axis(fig, _months(monthly["year_month"]))
    return _layout(fig, "Monthly profit (hatched red = loss)", showlegend=False)


def growth_bars(monthly: pd.DataFrame, value_col: str, status_col: str, title: str) -> go.Figure:
    """Growth (%) per month; unavailable months are grey ``×`` markers with the reason, never 0 %."""
    if monthly.empty:
        return empty_figure(title=title)
    x = _months(monthly["year_month"])
    values = monthly[value_col]
    defined = values.notna().to_numpy()
    fig = go.Figure()
    if defined.any():
        dv = values[defined]
        colors, patterns = _sign_colors(dv)
        fig.add_trace(go.Bar(
            x=[x[i] for i in np.flatnonzero(defined)], y=dv.tolist(), name="Growth",
            marker=dict(color=colors, pattern=dict(shape=patterns, fgcolor="white", size=6)),
            hovertemplate="%{x|%b %Y}<br>%{y:+,.1f}%<extra></extra>", showlegend=False))
    if (~defined).any():
        idx = np.flatnonzero(~defined)
        fig.add_trace(go.Scatter(
            x=[x[i] for i in idx], y=[0] * len(idx), mode="markers", name="Not available",
            marker=dict(symbol="x-thin-open", size=9, color=NEUTRAL, line=dict(width=2, color=NEUTRAL)),
            customdata=[[STATUS_TEXT.get(s, s)] for s in monthly[status_col].iloc[idx]],
            hovertemplate="%{x|%b %Y}<br>Not available: %{customdata[0]}<extra></extra>"))
    fig.add_hline(y=0, line=dict(color=NAVY, width=1))
    fig.update_yaxes(title="Growth (%)", ticksuffix="%", gridcolor=GRID)
    _time_axis(fig, x)
    return _layout(fig, title, margin=dict(t=90, l=10, r=10, b=10))


def seasonality_heatmap(matrix: pd.DataFrame) -> go.Figure:
    """Month × year sales (``temporal.seasonality_matrix``); n/a = month not fully selected."""
    if matrix.empty or matrix.isna().all().all():
        return empty_figure("No complete months selected.", "Seasonality: monthly sales by year")
    z = matrix.to_numpy(dtype=float)
    text = [[("n/a" if math.isnan(v) else _usd_text(v)) for v in row] for row in z]
    fig = go.Figure(go.Heatmap(
        z=z.tolist(), x=[str(c) for c in matrix.columns], y=[str(i) for i in matrix.index], colorscale=SEQUENTIAL,
        text=text, texttemplate="%{text}", hoverongaps=False, colorbar=dict(title="Sales", **MONEY_TICKS),
        hovertemplate="%{y} %{x}<br>Sales: %{z:$,.2f}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", title=None)
    fig.update_xaxes(title=None, type="category")
    return _layout(fig, "Seasonality: monthly sales by year (n/a = month not fully selected)", height=460)


def annual_panels(annual: pd.DataFrame) -> go.Figure:
    """Annual sales and profit side by side (no dual axis); partially selected years drawn lighter."""
    if annual.empty:
        return empty_figure(title="Annual performance")
    years = [str(y) for y in annual["order_year"]]
    partial = (annual["year_status"] != "complete").tolist()
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Sales", "Profit"), horizontal_spacing=0.12)
    fig.add_trace(go.Bar(x=years, y=annual["sales"].tolist(), name="Sales",
                         marker=dict(color=[LIGHT_BLUE if p else BLUE for p in partial], line=dict(color=BLUE, width=1.5)),
                         customdata=[["partial year" if p else "complete year"] for p in partial],
                         hovertemplate="%{x}<br>Sales: %{y:$,.2f}<br>%{customdata[0]}<extra></extra>"), 1, 1)
    colors, patterns = _sign_colors(annual["profit"])
    fig.add_trace(go.Bar(x=years, y=annual["profit"].tolist(), name="Profit",
                         marker=dict(color=colors, pattern=dict(shape=patterns, fgcolor="white", size=6)),
                         hovertemplate="%{x}<br>Profit: %{y:$,.2f}<extra></extra>"), 1, 2)
    fig.update_yaxes(**MONEY_TICKS, gridcolor=GRID)
    fig.update_xaxes(type="category")
    return _layout(fig, "Annual sales and profit (lighter bars = partially selected year)", showlegend=False)


def quarterly_share_bars(quarterly: pd.DataFrame) -> go.Figure:
    q = quarterly[quarterly["share_of_year_pct"].notna()] if not quarterly.empty else quarterly
    if q.empty:
        return empty_figure("No complete calendar year is selected, so quarterly shares are not shown.",
                            "Quarterly share of annual sales")
    fig = go.Figure()
    shades = ["#BFDBFE", "#60A5FA", "#2563EB", "#1E3A8A"]
    for quarter in (1, 2, 3, 4):
        part = q[q["quarter"] == quarter]
        fig.add_trace(go.Bar(x=[str(y) for y in part["year"]], y=part["share_of_year_pct"].tolist(), name=f"Q{quarter}",
                             marker_color=shades[quarter - 1], marker_line=dict(color=NAVY, width=1),
                             hovertemplate=f"Q{quarter} " + "%{x}: %{y:.1f}% of the year's sales<extra></extra>"))
    fig.update_layout(barmode="group")
    fig.update_yaxes(title="Share of the year's sales (%)", ticksuffix="%", gridcolor=GRID)
    fig.update_xaxes(type="category")
    return _layout(fig, "Quarterly share of annual sales (complete years only)")


# --------------------------------------------------------------------------- groups
_NAMES = {"sales": "Sales", "profit": "Profit", "margin_pct": "Profit margin", "aov": "Avg. order value",
          "lines": "Order lines", "loss_line_pct": "Loss-making lines"}


def group_panels(frame: pd.DataFrame, key: str, title: str,
                 measures: tuple[str, ...] = ("sales", "profit", "margin_pct")) -> go.Figure:
    """One small horizontal-bar panel per measure for a group summary (category, region, segment …)."""
    if frame.empty:
        return empty_figure(title=title)
    fig = make_subplots(rows=1, cols=len(measures), subplot_titles=["<br>".join(_NAMES[m].rsplit(" ", 1)) for m in measures],
                        horizontal_spacing=0.09, shared_yaxes=True)
    fig.update_annotations(font_size=13)
    labels = [str(v) for v in frame[key]]
    for i, m in enumerate(measures, start=1):
        vals = frame[m]
        if m in ("profit", "margin_pct"):
            colors, patterns = _sign_colors(vals.fillna(0))
        else:
            colors, patterns = [BLUE if m == "sales" else NEUTRAL] * len(vals), [""] * len(vals)
        fmt = "%{x:$,.2f}" if m in ("sales", "profit", "aov") else ("%{x:,.2f}%" if m.endswith("pct") else "%{x:,}")
        fig.add_trace(go.Bar(y=labels, x=vals.tolist(), name=_NAMES[m], orientation="h",
                             marker=dict(color=colors, pattern=dict(shape=patterns, fgcolor="white", size=6)),
                             hovertemplate=f"%{{y}}<br>{_NAMES[m]}: {fmt}<extra></extra>"), 1, i)
        if m in ("sales", "profit", "aov"):
            fig.update_xaxes(**MONEY_TICKS, row=1, col=i)
        elif m.endswith("pct"):
            fig.update_xaxes(ticksuffix="%", row=1, col=i)
    fig.update_xaxes(gridcolor=GRID, zeroline=True, zerolinecolor=NAVY, nticks=3)
    fig.update_yaxes(autorange="reversed", automargin=True)
    return _layout(fig, title, height=max(260, 46 * len(labels) + 140), showlegend=False, margin=dict(t=90, l=10, r=10, b=10))


def ranked_profit_bars(frame: pd.DataFrame, label_col: str, title: str, height: int | None = None) -> go.Figure:
    """Horizontal profit bars, largest profit at the top."""
    if frame.empty:
        return empty_figure(title=title)
    f = frame.sort_values(["profit", label_col], kind="mergesort")
    colors, patterns = _sign_colors(f["profit"])
    fig = go.Figure(go.Bar(
        x=f["profit"].tolist(), y=[str(v) for v in f[label_col]], orientation="h",
        marker=dict(color=colors, pattern=dict(shape=patterns, fgcolor="white", size=6)),
        customdata=np.column_stack([f["sales"].to_numpy(), f["margin_pct"].to_numpy()]).tolist(),
        hovertemplate="%{y}<br>Profit: %{x:$,.2f}<br>Sales: %{customdata[0]:$,.2f}<br>Margin: %{customdata[1]:.2f}%<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=NAVY, width=1))
    fig.update_xaxes(title="Profit (USD)", **MONEY_TICKS, gridcolor=GRID)
    fig.update_yaxes(title=None, automargin=True)
    return _layout(fig, title, height=height or max(300, 26 * len(f) + 90), showlegend=False)


def sales_treemap(categories: pd.DataFrame, subcategories: pd.DataFrame) -> go.Figure:
    """Area = sales; colour = profit margin (red–neutral–blue centred at 0); explicit "All categories" root."""
    if subcategories.empty:
        return empty_figure(title="Sales by category and subcategory")
    ids = ["All"] + list(categories["category"]) + [f"{c}/{s}" for c, s in zip(subcategories["category"],
                                                                                subcategories["subcategory"])]
    labels = ["All categories"] + list(categories["category"]) + list(subcategories["subcategory"])
    parents = [""] + ["All"] * len(categories) + list(subcategories["category"])
    values = [float(categories["sales"].sum())] + categories["sales"].tolist() + subcategories["sales"].tolist()
    margins = categories["margin_pct"].tolist() + subcategories["margin_pct"].tolist()
    finite = [abs(m) for m in margins if m == m]
    limit = max(finite) if finite else 1.0
    margin_text = ["—"] + [percent(m, 1) for m in margins]
    shades = [0.5] + [0.5 if m != m else min(1.0, max(0.0, (m + limit) / (2 * limit))) for m in margins]
    text_colours = [_readable_text_colour(c) for c in sample_colorscale(DIVERGING, shades)]
    fig = go.Figure(go.Treemap(
        ids=ids, labels=labels, parents=parents, values=values, branchvalues="total",
        marker=dict(colors=[0.0] + margins, colorscale=DIVERGING, cmid=0, cmin=-limit, cmax=limit,
                    colorbar=dict(title="Margin", ticksuffix="%")),
        texttemplate="<b>%{label}</b><br>%{customdata[0]}<br>%{customdata[1]}", textfont=dict(color=text_colours),
        customdata=[[_usd_text(v), m] for v, m in zip(values, margin_text)],
        hovertemplate="<b>%{label}</b><br>Sales: %{value:$,.2f}<br>Margin: %{customdata[1]}<extra></extra>"))
    return _layout(fig, "Sales by category and subcategory (area = sales, colour = profit margin)", height=520,
                   uniformtext=dict(minsize=TREEMAP_MIN_TEXT_PX, mode="hide"))


def product_bars(rankings: pd.DataFrame, rank_group: str, metric: str, title: str) -> go.Figure:
    """Top or bottom products (``aggregations.product_rankings`` output)."""
    f = rankings[rankings["rank_group"] == rank_group] if not rankings.empty else rankings
    if f.empty:
        return empty_figure(title=title)
    f = f.iloc[::-1]
    vals = f[metric]
    colors, patterns = _sign_colors(vals) if metric in ("profit", "margin_pct") else ([BLUE] * len(f), [""] * len(f))
    fmt = "%{x:$,.2f}" if metric in ("profit", "sales") else ("%{x:.2f}%" if metric == "margin_pct" else "%{x:,}")
    fig = go.Figure(go.Bar(
        x=vals.tolist(), y=[f"{r}. {_short(n)}" for r, n in zip(f["rank"], f["product_name"])], orientation="h",
        marker=dict(color=colors, pattern=dict(shape=patterns, fgcolor="white", size=6)),
        customdata=np.column_stack([f["lines"], f["orders"], f["product_name"], f["subcategory"]]).tolist(),
        hovertemplate=f"%{{customdata[2]}} (%{{customdata[3]}})<br>{metric.replace('_pct', ' %').capitalize()}: {fmt}"
                      "<br>Order lines: %{customdata[0]} · orders: %{customdata[1]}<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=NAVY, width=1))
    fig.update_yaxes(automargin=True, title=None)
    fig.update_xaxes(gridcolor=GRID, **(MONEY_TICKS if metric in ("profit", "sales") else {"tickformat": "~s"}),
                     tickangle=0, nticks=4)
    return _layout(fig, title, height=max(300, 30 * len(f) + 90), showlegend=False)


# --------------------------------------------------------------------------- geography
STATE_RANK_METRICS = {"profit": "Profit", "sales": "Sales", "margin_pct": "Profit margin"}


def state_ranking_bars(states: pd.DataFrame, metric: str = "profit") -> go.Figure:
    """Ranking of every state with records (``aggregations.state_summary``), best at the top.

    Replaces a geographic map: it needs no geometry download and shows exact, comparable lengths. Labels
    are "Name (XX)"; profit and margin bars are blue for gains and hatched red for losses.
    """
    title = f"State ranking by {STATE_RANK_METRICS.get(metric, metric).lower()} (all states with records)"
    if states.empty:
        return empty_figure(title=title)
    if metric not in STATE_RANK_METRICS:
        raise ValueError("metric must be profit, sales or margin_pct")
    f = states.sort_values([metric, "state"], ascending=[True, False], kind="mergesort", na_position="first")
    vals = f[metric]
    if metric == "sales":
        colors, patterns = [BLUE] * len(f), [""] * len(f)
    else:
        colors, patterns = _sign_colors(vals.fillna(0))
    fmt = "%{x:,.2f}%" if metric == "margin_pct" else "%{x:$,.2f}"
    fig = go.Figure(go.Bar(
        x=vals.tolist(), y=[f"{s} ({c})" for s, c in zip(f["state"], f["state_code"])], orientation="h",
        marker=dict(color=colors, pattern=dict(shape=patterns, fgcolor="white", size=6)),
        customdata=np.column_stack([f["region"], f["sales"], f["profit"], f["margin_pct"].fillna(0)]).tolist(),
        hovertemplate="%{y} · %{customdata[0]}<br>" + STATE_RANK_METRICS[metric] + ": " + fmt
                      + "<br>Sales: %{customdata[1]:$,.2f}<br>Profit: %{customdata[2]:$,.2f}"
                        "<br>Margin: %{customdata[3]:.2f}%<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=NAVY, width=1))
    axis = dict(ticksuffix="%") if metric == "margin_pct" else MONEY_TICKS
    fig.update_xaxes(title=STATE_RANK_METRICS[metric] + (" (%)" if metric == "margin_pct" else " (USD)"), **axis,
                     gridcolor=GRID, side="top")
    fig.update_yaxes(title=None, automargin=True, tickfont=dict(size=12))
    return _layout(fig, title, height=max(320, 21 * len(f) + 140), showlegend=False,
                   margin=dict(t=110, l=10, r=10, b=10))


# --------------------------------------------------------------------------- discounts
def discount_profit_scatter(discount, profit) -> go.Figure:
    """Line-level scatter of exactly two numeric arrays; no index, identifiers, text or customdata."""
    x = np.asarray(discount, dtype="float64")
    y = np.asarray(profit, dtype="float64")
    if x.shape != y.shape:
        raise ValueError("discount and profit must have the same length")
    title = f"Discount vs. profit per order line (n = {len(x):,})"
    if len(x) == 0:
        return empty_figure(title=title)
    fig = go.Figure()
    for mask, name, color, symbol in ((y > 0, "Profit", BLUE, "circle"), (y == 0, "Zero profit", NEUTRAL, "diamond"),
                                      (y < 0, "Loss", RED, "x")):
        if mask.any():
            fig.add_trace(go.Scatter(x=x[mask].tolist(), y=y[mask].tolist(), mode="markers", name=name,
                                     marker=dict(color=color, size=6, opacity=0.35, symbol=symbol),
                                     hovertemplate="Discount: %{x:.0%}<br>Profit: %{y:$,.2f}<extra></extra>"))
    fig.add_hline(y=0, line=dict(color=NAVY, width=1))
    fig.update_xaxes(title="Discount (share of list price)", tickformat=".0%", gridcolor=GRID)
    fig.update_yaxes(title="Profit per order line (USD)", **MONEY_TICKS, gridcolor=GRID)
    return _layout(fig, title, height=470, margin=dict(t=60, l=10, r=10, b=100),
                   legend=dict(orientation="h", yref="container", y=0.0, yanchor="bottom", xanchor="left", x=0.0))


def discount_band_panels(bands: pd.DataFrame) -> go.Figure:
    if bands.empty or int(bands["lines"].sum()) == 0:
        return empty_figure(title="Profitability by discount band")
    f = bands.assign(discount_band=bands["discount_band"].astype(str))
    return group_panels(f, "discount_band", "Profitability by discount band", measures=("lines", "margin_pct", "loss_line_pct"))

