"""Filter engine: specification, domain, dependent filters and the visible/context split.

Semantics
---------
* An empty selection (``()``) means **All**; values within one dimension combine with OR, dimensions
  combine with AND; date bounds are inclusive.
* A valid combination that matches nothing is an **empty result**; it never falls back to all data.
* Dependent pairs Region → State and Category → Subcategory: changing a parent keeps compatible child
  selections, removes incompatible ones (with a notice) and, if none remain, shows all children within
  the selected parents. Clearing a parent (All) keeps child selections.
* Option lists come from the full loaded dataset, so changing dates never invalidates selections.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field, replace

import pandas as pd

from .errors import FilterValidationError

DIMENSIONS: dict[str, str] = {          # FilterSpec field -> dataset column
    "regions": "region",
    "states": "state",
    "categories": "category",
    "subcategories": "subcategory",
    "segments": "segment",
}
DEPENDENTS: dict[str, str] = {"states": "regions", "subcategories": "categories"}   # child -> parent
COMPARISON_LOOKBACK_MONTHS = 12   # year-over-year needs 12 earlier months
_LABELS = {"regions": "region", "states": "state", "categories": "category", "subcategories": "subcategory",
           "segments": "segment"}


@dataclass(frozen=True)
class FilterSpec:
    """Filter state. Empty tuples mean All; ``None`` dates mean the coverage start/end."""

    start_date: dt.date | None = None
    end_date: dt.date | None = None
    regions: tuple[str, ...] = ()
    states: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    subcategories: tuple[str, ...] = ()
    segments: tuple[str, ...] = ()

    def normalized(self) -> "FilterSpec":
        values = {}
        for name in DIMENSIONS:
            raw = getattr(self, name)
            if isinstance(raw, str) or not isinstance(raw, (tuple, list, set, frozenset)):
                raise FilterValidationError(f"`{name}` must be a collection of strings.", code="invalid_type",
                                            dimension=name)
            if not all(isinstance(v, str) for v in raw):
                raise FilterValidationError(f"`{name}` may contain strings only.", code="invalid_type", dimension=name)
            values[name] = tuple(sorted(set(raw)))
        return replace(self, start_date=_as_date(self.start_date, "start_date"),
                       end_date=_as_date(self.end_date, "end_date"), **values)


def _as_date(value, name: str) -> dt.date | None:
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value)
        except ValueError:
            pass
    raise FilterValidationError(f"`{name}` must be a date (YYYY-MM-DD).", code="invalid_type", dimension=name)


def reset_filters() -> FilterSpec:
    return FilterSpec()


@dataclass(frozen=True)
class FilterDomain:
    """Valid values and hierarchies of the full (unfiltered) dataset."""

    values: dict[str, tuple[str, ...]]
    children_of: dict[str, dict[str, tuple[str, ...]]]
    coverage_start: dt.date        # first day of the first observed month
    coverage_end: dt.date          # last day of the last observed month

    @property
    def coverage_months(self) -> pd.PeriodIndex:
        return pd.period_range(self.coverage_start, self.coverage_end, freq="M")

    @classmethod
    def from_frame(cls, frame: pd.DataFrame) -> "FilterDomain":
        if frame.empty:
            raise FilterValidationError("Cannot build filter options from an empty dataset.", code="empty_dataset")
        values = {name: tuple(sorted(frame[col].unique())) for name, col in DIMENSIONS.items()}
        children_of = {}
        for child, parent in DEPENDENTS.items():
            pairs = frame[[DIMENSIONS[parent], DIMENSIONS[child]]].drop_duplicates()
            children_of[child] = {p: tuple(sorted(g[DIMENSIONS[child]])) for p, g in pairs.groupby(DIMENSIONS[parent])}
        first = frame["order_date"].min().to_period("M")
        last = frame["order_date"].max().to_period("M")
        return cls(values=values, children_of=children_of, coverage_start=first.start_time.date(),
                   coverage_end=last.end_time.date())

    def options(self, dimension: str, spec: FilterSpec | None = None) -> tuple[str, ...]:
        """Sorted options; children are limited to the selected parents (all when the parent is All)."""
        if dimension not in DEPENDENTS:
            return self.values[dimension]
        parents = () if spec is None else getattr(spec, DEPENDENTS[dimension])
        if not parents:
            return self.values[dimension]
        mapping = self.children_of[dimension]
        return tuple(sorted({c for p in parents for c in mapping.get(p, ())}))


@dataclass(frozen=True)
class FilterNotice:
    kind: str            # "removed_incompatible" | "reset_to_all_within_parents" | "removed_unknown"
    dimension: str
    parent_dimension: str | None
    removed: tuple[str, ...]
    kept: tuple[str, ...]
    message: str


@dataclass(frozen=True)
class FilterResolution:
    spec: FilterSpec
    notices: tuple[FilterNotice, ...] = ()


def _check_known(spec: FilterSpec, domain: FilterDomain) -> None:
    for name in DIMENSIONS:
        unknown = tuple(v for v in getattr(spec, name) if v not in domain.values[name])
        if unknown:
            raise FilterValidationError(f"Unknown {_LABELS[name]} value(s): {', '.join(unknown)}.",
                                        code="unknown_value", dimension=name, values=unknown)


def resolve_dependents(spec: FilterSpec, domain: FilterDomain) -> FilterResolution:
    """Reconcile child selections with the selected parents (see module docstring).
    Unknown values are invalid (not incompatible) and raise ``FilterValidationError``."""
    spec = spec.normalized()
    _check_known(spec, domain)
    notices, updates = [], {}
    for child, parent in DEPENDENTS.items():
        selected = getattr(spec, child)
        if not selected:
            continue
        allowed = set(domain.options(child, spec))
        kept = tuple(v for v in selected if v in allowed)
        removed = tuple(v for v in selected if v not in allowed)
        if not removed:
            continue
        parents = ", ".join(getattr(spec, parent))
        if kept:
            msg = (f"Removed {_LABELS[child]} selection(s) outside the selected {_LABELS[parent]}(s) ({parents}): "
                   f"{', '.join(removed)}. Kept: {', '.join(kept)}.")
            notices.append(FilterNotice("removed_incompatible", child, parent, removed, kept, msg))
        else:
            msg = (f"None of the selected {_LABELS[child]} values ({', '.join(removed)}) belong to the selected "
                   f"{_LABELS[parent]}(s) ({parents}); showing all {_LABELS[child]} values within {parents}.")
            notices.append(FilterNotice("reset_to_all_within_parents", child, parent, removed, (), msg))
        updates[child] = kept
    return FilterResolution(replace(spec, **updates), tuple(notices))


def validate(spec: FilterSpec, domain: FilterDomain) -> FilterSpec:
    """Strict validation; returns the normalized spec with explicit dates."""
    spec = spec.normalized()
    _check_known(spec, domain)
    for child, parent in DEPENDENTS.items():
        bad = tuple(v for v in getattr(spec, child) if v not in domain.options(child, spec))
        if bad:
            raise FilterValidationError(
                f"{_LABELS[child].capitalize()} value(s) {', '.join(bad)} are not within the selected "
                f"{_LABELS[parent]}(s).", code="incompatible_child", dimension=child, values=bad)
    start = spec.start_date or domain.coverage_start
    end = spec.end_date or domain.coverage_end
    if start > end:
        raise FilterValidationError(f"The start date {start} is after the end date {end}.", code="reversed_dates",
                                    dimension="dates")
    if start < domain.coverage_start or end > domain.coverage_end:
        raise FilterValidationError(f"Dates must lie within {domain.coverage_start} – {domain.coverage_end}.",
                                    code="out_of_coverage", dimension="dates")
    return replace(spec, start_date=start, end_date=end)


@dataclass(frozen=True)
class ReportingPeriod:
    start_date: dt.date
    end_date: dt.date
    coverage_start: dt.date
    coverage_end: dt.date

    @property
    def months(self) -> pd.PeriodIndex:
        return pd.period_range(self.start_date, self.end_date, freq="M")

    @property
    def coverage_months(self) -> pd.PeriodIndex:
        return pd.period_range(self.coverage_start, self.coverage_end, freq="M")

    def month_status(self, month: pd.Period) -> str:
        """``complete`` / ``partial_selected`` / ``not_selected`` / ``unavailable`` (outside coverage)."""
        if month not in self.coverage_months:
            return "unavailable"
        first, last = month.start_time.date(), month.end_time.date()
        if last < self.start_date or first > self.end_date:
            return "not_selected"
        if first >= self.start_date and last <= self.end_date:
            return "complete"
        return "partial_selected"

    def year_is_complete(self, year: int) -> bool:
        return self.start_date <= dt.date(year, 1, 1) and dt.date(year, 12, 31) <= self.end_date

    @property
    def context_start(self) -> dt.date:
        first = pd.Period(self.start_date, freq="M") - COMPARISON_LOOKBACK_MONTHS
        return max(first.start_time.date(), self.coverage_start)


@dataclass(frozen=True)
class FilteredData:
    """``visible``: all filters including dates — the only input for totals, KPIs and rankings.
    ``context``: the same non-date filters from up to 12 months before the selected start through the
    selected end (never later) — used only for month-over-month, year-over-year and moving averages."""

    visible: pd.DataFrame
    context: pd.DataFrame = field(repr=False)
    spec: FilterSpec
    period: ReportingPeriod

    @property
    def is_empty(self) -> bool:
        return self.visible.empty


def _dimension_mask(frame: pd.DataFrame, spec: FilterSpec) -> pd.Series:
    mask = pd.Series(True, index=frame.index)
    for name, col in DIMENSIONS.items():
        selected = getattr(spec, name)
        if selected:
            mask &= frame[col].isin(selected)
    return mask


def _date_mask(frame: pd.DataFrame, start: dt.date, end: dt.date) -> pd.Series:
    dates = frame["order_date"]
    return (dates >= pd.Timestamp(start)) & (dates < pd.Timestamp(end) + pd.Timedelta(days=1))


def apply_filters(frame: pd.DataFrame, spec: FilterSpec, domain: FilterDomain) -> FilteredData:
    """Filter without mutating ``frame``; a combination with no matches returns empty frames."""
    spec = validate(spec, domain)
    period = ReportingPeriod(spec.start_date, spec.end_date, domain.coverage_start, domain.coverage_end)
    dims = _dimension_mask(frame, spec)
    visible = frame.loc[dims & _date_mask(frame, spec.start_date, spec.end_date)]
    context = frame.loc[dims & _date_mask(frame, period.context_start, spec.end_date)]
    return FilteredData(visible=visible.copy(), context=context.copy(), spec=spec, period=period)
