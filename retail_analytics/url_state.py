"""URL query-parameter contract: parse, validate and serialize the dashboard state (pure Python).

Parameters (repeated keys carry multiple values)::

    view        overview | sales-trends | category-product | geography-customer | discounts | methodology
    start, end  inclusive dates (YYYY-MM-DD) inside the dataset's calendar coverage
    region, state, category, subcategory, segment   exact dataset values (repeatable)

Policy
------
* The URL can only describe a *view* and *filters*. There is no parameter that selects a data source,
  path, file or mode; any other parameter (for example ``data``, ``path`` or ``mode``) is ignored with a
  notice, and its name and value are never echoed.
* Invalid filter input (unknown values, malformed / reversed / out-of-coverage dates, conflicting repeated
  dates, oversized input) is **blocking**: the dashboard shows a validation message and no results until the
  user corrects the filters or resets. A restricted link never silently becomes an unfiltered view.
* An unknown or ambiguous ``view`` falls back to the Executive Overview with a notice.
* Child selections outside the parent selection are reconciled with ``resolve_dependents`` and reported.
* Untrusted text is echoed only after :func:`safe_text` (plain characters, length-limited).
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import quote, urlencode

from .errors import FilterValidationError
from .filters import FilterDomain, FilterSpec, resolve_dependents

VIEWS: dict[str, str] = {
    "overview": "Executive Overview",
    "sales-trends": "Sales Trends & Growth",
    "category-product": "Category & Product Performance",
    "geography-customer": "Geographic & Customer Analysis",
    "discounts": "Discount & Profitability",
    "methodology": "About & Methodology",
}
DEFAULT_VIEW = "overview"
DIMENSION_PARAMS: dict[str, str] = {"region": "regions", "state": "states", "category": "categories",
                                    "subcategory": "subcategories", "segment": "segments"}
DATE_PARAMS: dict[str, str] = {"start": "start_date", "end": "end_date"}
PARAM_ORDER: tuple[str, ...] = ("view", "start", "end", "region", "state", "category", "subcategory", "segment")
ALLOWED_PARAMS = frozenset(PARAM_ORDER)
MAX_VALUE_LENGTH = 80
MAX_VALUES_PER_PARAM = 60
MAX_PARAMS = 30
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
_UNSAFE = re.compile(r"[^A-Za-z0-9 .,'&()\-]")


def safe_text(value: str, limit: int = 40) -> str:
    text = _UNSAFE.sub("?", str(value))
    return text if len(text) <= limit else text[: limit - 1] + "…"


@dataclass(frozen=True)
class UrlState:
    view: str
    spec: FilterSpec
    notices: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()

    @property
    def blocked(self) -> bool:
        return bool(self.errors)


def _values(raw) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(v) for v in raw]
    return [str(raw)]


def parse(params: Mapping[str, object], domain: FilterDomain) -> UrlState:
    notices: list[str] = []
    errors: list[str] = []
    keys = [str(k) for k in params]
    unexpected = [k for k in keys if k not in ALLOWED_PARAMS]       # their values are never read
    data = {str(k): _values(v) for k, v in params.items() if str(k) in ALLOWED_PARAMS}
    if len(keys) > MAX_PARAMS or any(len(v) > MAX_VALUES_PER_PARAM for v in data.values()) or any(
            len(x) > MAX_VALUE_LENGTH for v in data.values() for x in v):
        return UrlState(DEFAULT_VIEW, FilterSpec(), (), (
            "The link is too large or malformed to be interpreted safely. Reset the filters to continue.",))
    if unexpected:
        notices.append(f"Ignored {len(unexpected)} unsupported link parameter(s).")

    views = sorted(set(data.get("view", [])))
    if not views:
        view = DEFAULT_VIEW
    elif len(views) == 1 and views[0] in VIEWS:
        view = views[0]
    else:
        view = DEFAULT_VIEW
        notices.append("The link named an unknown or ambiguous view; showing the Executive Overview.")

    dates: dict[str, dt.date | None] = {}
    for param, field in DATE_PARAMS.items():
        vals = sorted(set(data.get(param, [])))
        if not vals:
            dates[field] = None
            continue
        if len(vals) > 1:
            errors.append(f"The link contains conflicting `{param}` dates.")
            dates[field] = None
            continue
        try:
            if not _ISO.fullmatch(vals[0]):
                raise ValueError
            dates[field] = dt.date.fromisoformat(vals[0])
        except ValueError:
            errors.append(f"The `{param}` date in the link is not a valid date (expected YYYY-MM-DD).")
            dates[field] = None
    start, end = dates["start_date"], dates["end_date"]
    for name, d in (("start", start), ("end", end)):
        if d is not None and not (domain.coverage_start <= d <= domain.coverage_end):
            errors.append(f"The `{name}` date {d.isoformat()} is outside the available data "
                          f"({domain.coverage_start.isoformat()} – {domain.coverage_end.isoformat()}).")
    if start and end and start > end and not errors:
        errors.append(f"The link's start date {start.isoformat()} is after its end date {end.isoformat()}.")

    dims: dict[str, tuple[str, ...]] = {}
    for param, field in DIMENSION_PARAMS.items():
        vals = sorted(set(data.get(param, [])))
        unknown = [v for v in vals if v not in domain.values[field]]
        if unknown:
            errors.append(f"Unknown {param} value(s) in the link: {', '.join(safe_text(v) for v in unknown[:5])}.")
        dims[field] = tuple(v for v in vals if v in domain.values[field])

    def inside(d):
        return d if d is not None and domain.coverage_start <= d <= domain.coverage_end else None

    start, end = inside(start), inside(end)
    if start and end and start > end:
        start = end = None
    spec = FilterSpec(start_date=None if start == domain.coverage_start else start,
                      end_date=None if end == domain.coverage_end else end, **dims)
    try:
        resolution = resolve_dependents(spec, domain)
    except FilterValidationError as exc:
        return UrlState(view, FilterSpec(), tuple(notices), tuple(errors) + (str(exc),))
    notices += [f"Link adjusted: {n.message}" for n in resolution.notices]
    return UrlState(view, resolution.spec, tuple(notices), tuple(errors))


def serialize(view: str, spec: FilterSpec, domain: FilterDomain) -> dict[str, list[str]]:
    """Canonical parameters: fixed order, sorted values, defaults omitted; ``view`` always included."""
    spec = spec.normalized()
    out: dict[str, list[str]] = {"view": [view if view in VIEWS else DEFAULT_VIEW]}
    if spec.start_date and spec.start_date != domain.coverage_start:
        out["start"] = [spec.start_date.isoformat()]
    if spec.end_date and spec.end_date != domain.coverage_end:
        out["end"] = [spec.end_date.isoformat()]
    for param, field in DIMENSION_PARAMS.items():
        values = getattr(spec, field)
        if values:
            out[param] = list(values)
    return {k: out[k] for k in PARAM_ORDER if k in out}


def query_string(params: Mapping[str, list[str]]) -> str:
    return urlencode([(k, v) for k in PARAM_ORDER if k in params for v in params[k]], quote_via=quote)
