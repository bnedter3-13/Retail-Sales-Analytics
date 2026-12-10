"""Session state, URL synchronization and the global sidebar filters.

Source of truth
---------------
1. On the first run of a browser session the URL is parsed (``url_state.parse``) and the widgets are
   initialized from it; the URL is not read again in that session.
2. Afterwards the widgets (``st.session_state``, which is per browser session) are the only source of truth.
3. At the end of every run the canonical URL for the validated state is written with ``st.query_params``
   (only when it differs), so an old URL can never override newer selections.
4. While the link contains blocking errors the URL is left unchanged and no results are shown until the
   user corrects a filter, accepts the valid filters shown, or resets.

The URL never selects a data source: only the view and filter values are read from it.
"""

from __future__ import annotations

import datetime as dt

import streamlit as st

from .. import url_state
from ..filters import FilterDomain, FilterSpec, resolve_dependents

DIM_KEYS = {"regions": "f_region", "states": "f_state", "categories": "f_category",
            "subcategories": "f_subcategory", "segments": "f_segment"}
LABELS = {"regions": "Region", "states": "State", "categories": "Category", "subcategories": "Subcategory",
          "segments": "Customer segment"}
PLACEHOLDERS = {"regions": "All regions", "states": "All states", "categories": "All categories",
                "subcategories": "All subcategories", "segments": "All segments"}
DATE_KEY, VIEW_KEY = "f_dates", "nav_view"


def initialize(domain: FilterDomain) -> None:
    ss = st.session_state
    if ss.get("_initialized"):
        return
    params = {k: st.query_params.get_all(k) for k in st.query_params.keys()}
    parsed = url_state.parse(params, domain)
    ss[VIEW_KEY] = parsed.view
    ss[DATE_KEY] = (parsed.spec.start_date or domain.coverage_start, parsed.spec.end_date or domain.coverage_end)
    for field, key in DIM_KEYS.items():
        ss[key] = list(getattr(parsed.spec, field))
    ss["_url_errors"] = list(parsed.errors)
    ss["_url_notices"] = list(parsed.notices)
    ss["_notices"] = []
    ss["_last_dates"] = ss[DATE_KEY]
    ss["_initialized"] = True


def _dates(domain: FilterDomain) -> tuple[dt.date, dt.date, bool]:
    """Selected dates; while the date picker holds only one date, keep the last complete range."""
    value = st.session_state.get(DATE_KEY)
    if isinstance(value, (tuple, list)) and len(value) == 2 and all(value):
        st.session_state["_last_dates"] = tuple(value)
        return value[0], value[1], True
    last = st.session_state.get("_last_dates", (domain.coverage_start, domain.coverage_end))
    return last[0], last[1], False


def current_spec(domain: FilterDomain) -> FilterSpec:
    ss = st.session_state
    start, end, _ = _dates(domain)
    return FilterSpec(start_date=None if start == domain.coverage_start else start,
                      end_date=None if end == domain.coverage_end else end,
                      **{field: tuple(ss.get(key, [])) for field, key in DIM_KEYS.items()}).normalized()


def _on_parent_change(domain: FilterDomain) -> None:
    resolution = resolve_dependents(current_spec(domain), domain)
    for field in ("states", "subcategories"):
        st.session_state[DIM_KEYS[field]] = list(getattr(resolution.spec, field))
    st.session_state["_notices"] = [n.message for n in resolution.notices]
    _clear_url_problems()


def _on_change() -> None:
    st.session_state["_notices"] = []
    _clear_url_problems()


def _clear_url_problems() -> None:
    st.session_state["_url_errors"] = []
    st.session_state["_url_notices"] = []


def reset_filters(domain: FilterDomain) -> None:
    """Full date range and every dimension All; the current view is kept."""
    st.session_state[DATE_KEY] = (domain.coverage_start, domain.coverage_end)
    st.session_state["_last_dates"] = st.session_state[DATE_KEY]
    for key in DIM_KEYS.values():
        st.session_state[key] = []
    st.session_state["_notices"] = []
    _clear_url_problems()


def accept_valid_filters() -> None:
    _clear_url_problems()


def render_filters(domain: FilterDomain, observed: tuple[dt.date, dt.date]) -> None:
    sb = st.sidebar
    sb.markdown("### Filters")
    sb.date_input("Date range (inclusive)", min_value=domain.coverage_start, max_value=domain.coverage_end,
                  key=DATE_KEY, on_change=_on_change, format="YYYY-MM-DD",
                  help=f"Orders are available from {observed[0]:%d %b %Y} to {observed[1]:%d %b %Y}.")
    if not _dates(domain)[2]:
        sb.info("Select an end date to apply the new date range.")
    spec = current_spec(domain)
    for field in ("regions", "states", "categories", "subcategories", "segments"):
        key = DIM_KEYS[field]
        options = list(domain.options(field, spec))
        if any(v not in options for v in st.session_state.get(key, [])):    # defensive; callbacks prevent this
            st.session_state[key] = [v for v in st.session_state[key] if v in options]
        parent = field in ("regions", "categories")
        sb.multiselect(LABELS[field], options, key=key, placeholder=PLACEHOLDERS[field],
                       on_change=_on_parent_change if parent else _on_change, args=(domain,) if parent else None)
        spec = current_spec(domain)
    sb.button("Reset filters", on_click=reset_filters, args=(domain,), width="stretch", key="reset_sidebar")


def show_filter_notices() -> None:
    for message in st.session_state.get("_notices", []):
        st.info(f"**Filter adjusted.** {message}", icon=":material/filter_alt:")


def sync_url(view: str, spec: FilterSpec, domain: FilterDomain) -> None:
    if st.session_state.get("_url_errors"):
        return
    target = url_state.serialize(view, spec, domain)
    current = {k: st.query_params.get_all(k) for k in st.query_params.keys()}
    if current != target:
        st.query_params.from_dict(target)
