"""Retail Sales Analytics — Streamlit entry point.

Run from the project root:

    streamlit run app.py

Flow of one rerun: verify and load the synthetic dataset (fail-closed) → initialize state from the URL
once per session → sidebar navigation and filters → one ``apply_filters`` call (visible data +
comparison context) → KPIs computed once → render the active view → write the canonical URL.
"""

from __future__ import annotations

import logging
from pathlib import Path

import streamlit as st

APP_DIR = Path(__file__).resolve().parent

st.set_page_config(page_title="Retail Sales Analytics", layout="wide")   # no page icon: avoids a font download
st.set_option("client.showErrorDetails", "none")   # safe error presentation even without the config file

import retail_analytics  # noqa: E402

# Import isolation: the package must come from this project, never from another location on sys.path.
if Path(retail_analytics.__file__).resolve().parent.parent != APP_DIR:
    st.error("The application package was not loaded from this project folder, so the dashboard was stopped. "
             "Start it with `streamlit run app.py` from the project folder.")
    st.stop()

from retail_analytics import config  # noqa: E402
from retail_analytics import data_loader  # noqa: E402
from retail_analytics import formatting as fmt  # noqa: E402
from retail_analytics.errors import (DataLoadError, DatasetIntegrityError, DatasetNotFoundError,  # noqa: E402
                                     FilterValidationError, SchemaValidationError)
from retail_analytics.filters import FilterDomain, apply_filters  # noqa: E402
from retail_analytics.metrics import compute_kpis  # noqa: E402
from retail_analytics.ui import state  # noqa: E402
from retail_analytics.ui.layout import ViewContext, blocked_state, header, note, synthetic_notice  # noqa: E402
from retail_analytics.ui.views import REGISTRY  # noqa: E402

log = logging.getLogger("retail_analytics.app")


def load_data():
    try:
        return data_loader.load_dataset(), data_loader.dataset_metadata()
    except DatasetNotFoundError as exc:
        synthetic_notice()
        st.warning(f"**The demonstration dataset is not available.** {exc}", icon=":material/warning:")
    except DatasetIntegrityError as exc:
        synthetic_notice()
        st.error(f"**The demonstration dataset failed its integrity check.** {exc}", icon=":material/error:")
    except SchemaValidationError as exc:
        synthetic_notice()
        st.error("**The demonstration dataset failed validation**, so no results are shown.\n\n"
                 + "\n".join(f"- {issue}" for issue in exc.issues[:20]), icon=":material/error:")
    except DataLoadError as exc:
        synthetic_notice()
        st.error(f"**The demonstration dataset could not be read.** {exc}", icon=":material/error:")
    except OSError as exc:
        log.warning("Dataset could not be opened: %r", exc)     # details (incl. paths) go to the server log only
        synthetic_notice()
        st.error(f"**The demonstration dataset could not be opened** ({type(exc).__name__}). No results are shown.",
                 icon=":material/error:")
    st.stop()


def filter_summary(spec) -> str:
    parts = [f"{label}: {', '.join(getattr(spec, field)) or 'All'}" for field, label in state.LABELS.items()]
    return " · ".join(fmt.markdown_cell(p) for p in parts)


def main() -> None:
    df, meta = load_data()
    synthetic_notice()          # always the first element of the page, before link or filter notices
    domain = FilterDomain.from_frame(df)
    st.session_state["_domain"] = domain
    observed = (df["order_date"].min().date(), df["order_date"].max().date())
    state.initialize(domain)

    with st.sidebar:
        st.markdown(f"## {config.APP_TITLE}")
        note(config.APP_SUBTITLE)
        st.radio("View", list(REGISTRY), key=state.VIEW_KEY, format_func=lambda v: REGISTRY[v][0])
        st.divider()
    state.render_filters(domain, observed)
    view = st.session_state[state.VIEW_KEY]
    title, render = REGISTRY[view]

    state.show_filter_notices()
    for notice in st.session_state.get("_url_notices", []):
        st.info(notice, icon=":material/link:")
    errors = st.session_state.get("_url_errors", [])
    if errors:
        header(title)
        blocked_state(errors)
        return

    spec = state.current_spec(domain)
    try:
        fd = apply_filters(df, spec, domain)
    except FilterValidationError as exc:
        header(title)
        st.error(f"**The filters cannot be applied:** {exc}", icon=":material/error:")
        return
    kpis = compute_kpis(fd.visible)

    with st.sidebar:
        st.divider()
        st.markdown(f"**Reporting period:** {fmt.period_label(fd.period.start_date, fd.period.end_date)}")
        st.markdown(f"**Matching order lines:** {fmt.integer(kpis.transaction_lines)}")
        note(f"Active filters — {filter_summary(fd.spec)}")
        note(config.SYNTHETIC_NOTICE)

    render(ViewContext(full=df, domain=domain, spec=spec, fd=fd, kpis=kpis, observed=observed, metadata=meta))
    state.sync_url(view, spec, domain)


main()
