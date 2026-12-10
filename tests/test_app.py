"""Headless application tests (streamlit.testing): every view, notices, links, empty/blocked states, safe errors."""

from __future__ import annotations

import tomllib

import pytest
from streamlit.testing.v1 import AppTest

from retail_analytics import config
from retail_analytics.charts import STATE_RANK_METRICS
from retail_analytics.ui.views import REGISTRY

from .apphelpers import APP, PROJECT_ROOT, copy_project, run_probe, visible_text

NOTICE = f"**{config.SYNTHETIC_NOTICE}**"


def run(**params) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=90)
    for key, value in params.items():
        at.query_params[key] = value
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def info_texts(at) -> list[str]:
    return [i.value for i in at.info]


@pytest.mark.parametrize("view", list(REGISTRY))
def test_every_view_renders_with_notice_first(view):
    at = run(view=view)
    assert info_texts(at)[0] == NOTICE and info_texts(at).count(NOTICE) == 1
    assert at.title[0].value == REGISTRY[view][0]
    assert not at.error
    assert at.query_params["view"] == view


def test_overview_shows_six_kpis_with_exact_values_in_help():
    at = run()
    labels = [m.label for m in at.metric]
    assert labels == ["Total Sales", "Total Profit", "Orders", "Total Quantity", "Profit Margin", "Average Order Value"]
    # help text is Markdown: "$" is escaped so amounts are never rendered as math
    assert at.metric[0].help.startswith("Exact: \\$4,") and at.metric[1].help.startswith("Exact: \\$")


def test_sidebar_states_the_data_is_synthetic():
    at = run()
    assert any(config.SYNTHETIC_NOTICE in m.value for m in at.sidebar.markdown)


def test_filter_change_updates_url_and_results():
    at = run()
    before = at.metric[0].value
    at.multiselect(key="f_region").set_value(["West"]).run()
    assert not at.exception
    assert at.query_params["region"] == "West"
    assert at.metric[0].value != before


def test_parent_change_removes_incompatible_child_with_notice():
    at = run(region="West", state="Oregon")
    at.multiselect(key="f_region").set_value(["South"]).run()
    assert at.multiselect(key="f_state").value == []
    assert any(t.startswith("**Filter adjusted.**") for t in info_texts(at))
    assert info_texts(at)[0] == NOTICE


def test_empty_selection_shows_empty_state_and_reset_restores():
    at = run(state="Delaware", subcategory="Computers", start="2021-01-01", end="2021-01-01")
    assert info_texts(at)[0] == NOTICE
    assert any(t.startswith("**No matching records.**") for t in info_texts(at))
    at.button(key="reset_empty").click().run()
    assert not any(t.startswith("**No matching records.**") for t in info_texts(at))
    assert "state" not in at.query_params


def test_invalid_link_blocks_results_then_valid_filters_can_be_accepted():
    at = run(region=["West", "Atlantis"])
    assert info_texts(at)[0] == NOTICE and info_texts(at).count(NOTICE) == 1
    assert at.error and "cannot be applied safely" in at.error[0].value and not at.metric
    at.button(key="accept_valid").click().run()
    assert not at.error and len(at.metric) == 6
    assert at.query_params["region"] in ("West", ["West"])


def test_invalid_link_reset():
    at = run(start="2023-02-30")
    assert at.error and not at.metric
    at.button(key="reset_blocked").click().run()
    assert not at.error and len(at.metric) == 6


def test_unknown_view_falls_back_to_overview():
    at = run(view="admin")
    assert at.title[0].value == REGISTRY["overview"][0]


def test_data_source_link_parameters_are_ignored_and_not_echoed():
    at = run(data="../../secret.csv", mode="original")
    texts = " ".join(info_texts(at))
    assert info_texts(at)[0] == NOTICE
    assert "Ignored 2 unsupported link parameter(s)." in texts
    assert "secret" not in texts and "original" not in texts
    assert len(at.metric) == 6 and "data" not in at.query_params and "mode" not in at.query_params


def test_markup_in_link_is_not_rendered():
    at = run(region="<img src=x onerror=alert(1)>")
    assert at.error and "<img" not in at.error[0].value


def test_independent_sessions_do_not_share_filters():
    a, b = run(), run()
    a.multiselect(key="f_region").set_value(["West"]).run()
    b.run()
    assert b.multiselect(key="f_region").value == [] and "region" not in b.query_params


def test_category_product_controls():
    at = run(view="category-product")
    top_n = at.number_input(key="top_n")
    assert (top_n.min, top_n.max, top_n.value) == (1, 25, 10)
    top_n.set_value(25).run()
    at.selectbox(key="rank_metric").set_value("sales").run()
    assert not at.exception


def test_geography_state_metric_switch():
    at = run(view="geography-customer")
    assert at.radio(key="state_metric").options == list(STATE_RANK_METRICS.values())
    for metric in ("sales", "margin_pct", "profit"):
        at.radio(key="state_metric").set_value(metric).run()
        assert not at.exception and at.radio(key="state_metric").value == metric


@pytest.mark.parametrize("break_it,heading", [
    (lambda root: (root / "data/demo" / config.DATASET_FILENAME).unlink(), "is not available"),
    (lambda root: (root / "data/demo" / config.DATASET_FILENAME).open("ab").write(b"x"), "failed its integrity check"),
    (lambda root: (root / "data/demo" / config.MANIFEST_FILENAME).write_text("{}"), "failed its integrity check"),
])
def test_unavailable_or_altered_dataset_fails_closed_with_safe_message(tmp_path, break_it, heading):
    root = copy_project(tmp_path / "copy")
    break_it(root)
    result = run_probe(root, tmp_path)
    text = visible_text(result)
    assert not result["exceptions"] and result["metrics"] == 0
    assert result["info"][0] == NOTICE and heading in text
    assert str(tmp_path) not in text and "/Users/" not in text and "Traceback" not in text


def test_streamlit_configuration():
    cfg = tomllib.loads((PROJECT_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert cfg["server"]["address"] == "127.0.0.1" and cfg["server"]["headless"] is True
    assert cfg["server"]["enableCORS"] is True and cfg["server"]["enableXsrfProtection"] is True
    assert cfg["server"]["maxUploadSize"] == 1
    assert cfg["browser"]["gatherUsageStats"] is False
    assert cfg["client"]["showErrorDetails"] == "none"


def test_app_source_avoids_raw_html_and_unreviewed_renderers():
    sources = [APP.read_text(encoding="utf-8")] + [p.read_text(encoding="utf-8")
                                                   for p in (PROJECT_ROOT / "retail_analytics").rglob("*.py")]
    banned = ("unsafe_allow_html", "st.html", "components.html", "components.v1", "st.latex", "pydeck",
              "mermaid", "choropleth", "scatter_geo", "mapbox", "st.file_uploader", "st.map(")
    for src in sources:
        for token in banned:
            assert token not in src, token
