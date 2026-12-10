"""Global filter semantics, dependent filters and the URL contract."""

from __future__ import annotations

import pytest

from retail_analytics import url_state
from retail_analytics.errors import FilterValidationError
from retail_analytics.filters import FilterSpec, apply_filters, resolve_dependents, validate

from . import reference as ref
from .conftest import d


def test_or_within_and_across_dimensions(frame, domain, rows):
    spec = FilterSpec(regions=("West", "South"), segments=("Enterprise",))
    fd = apply_filters(frame, spec, domain)
    exp = ref.select(rows, {"regions": ("West", "South"), "segments": ("Enterprise",)})
    assert len(fd.visible) == len(exp)
    assert set(fd.visible["region"]) == {"West", "South"} and set(fd.visible["segment"]) == {"Enterprise"}


def test_empty_selection_means_all(frame, domain):
    assert len(apply_filters(frame, FilterSpec(), domain).visible) == len(frame)


def test_inclusive_date_bounds(frame, domain, rows):
    fd = apply_filters(frame, FilterSpec(start_date=d("2022-05-01"), end_date=d("2022-05-31")), domain)
    exp = ref.select(rows, {"start": d("2022-05-01"), "end": d("2022-05-31")})
    assert len(fd.visible) == len(exp)
    assert fd.visible["order_date"].min().date() == min(r["date"] for r in exp)
    assert fd.visible["order_date"].max().date() == max(r["date"] for r in exp)


def test_options_follow_parents(domain):
    states = domain.options("states", FilterSpec(regions=("Northeast",)))
    assert "Vermont" in states and "Texas" not in states and len(states) == 9
    subs = domain.options("subcategories", FilterSpec(categories=("Lifestyle",)))
    assert subs == ("Personal Accessories", "Sports", "Travel Accessories")
    assert len(domain.options("states")) == 51


def test_dependent_filters_keep_valid_children_and_remove_invalid(domain):
    res = resolve_dependents(FilterSpec(regions=("West",), states=("California", "Texas")), domain)
    assert res.spec.states == ("California",) and res.notices[0].kind == "removed_incompatible"
    res = resolve_dependents(FilterSpec(regions=("West",), states=("Texas",)), domain)
    assert res.spec.states == () and res.notices[0].kind == "reset_to_all_within_parents"
    res = resolve_dependents(FilterSpec(categories=(), subcategories=("Audio",)), domain)
    assert res.spec.subcategories == ("Audio",) and not res.notices          # cleared parent keeps children


@pytest.mark.parametrize("spec,code", [
    (FilterSpec(regions=("Atlantis",)), "unknown_value"),
    (FilterSpec(regions=("West",), states=("Texas",)), "incompatible_child"),
    (FilterSpec(start_date=d("2023-05-01"), end_date=d("2023-04-01")), "reversed_dates"),
    (FilterSpec(start_date=d("2020-12-31")), "out_of_coverage"),
    (FilterSpec(regions="West"), "invalid_type"),
])
def test_invalid_filters_raise_and_never_fall_back(domain, spec, code):
    with pytest.raises(FilterValidationError) as info:
        validate(spec, domain)
    assert info.value.code == code


def test_valid_combination_without_matches_is_empty(frame, domain):
    fd = apply_filters(frame, FilterSpec(states=("Vermont",), start_date=d("2021-01-01"), end_date=d("2021-01-02")),
                       domain)
    assert fd.is_empty and fd.visible.empty


def test_context_window(frame, domain):
    fd = apply_filters(frame, FilterSpec(start_date=d("2023-04-10"), end_date=d("2023-08-20")), domain)
    assert fd.context["order_date"].min().date() >= d("2022-04-01")
    assert fd.context["order_date"].max().date() <= d("2023-08-20")
    assert fd.visible["order_date"].min().date() >= d("2023-04-10")


def test_url_round_trip(domain):
    spec = FilterSpec(start_date=d("2022-02-01"), end_date=d("2023-03-31"), regions=("West",),
                      states=("Oregon", "Washington"), segments=("Enterprise",))
    params = url_state.serialize("discounts", spec, domain)
    parsed = url_state.parse(params, domain)
    assert parsed.view == "discounts" and parsed.spec == spec.normalized() and not parsed.errors
    assert url_state.query_string(params).startswith("view=discounts&start=2022-02-01")


@pytest.mark.parametrize("params", [
    {"data": ["../../data.csv"]}, {"path": ["/etc/passwd"]}, {"dataset": ["https://example.com/x.csv"]},
    {"mode": ["original"]}, {"source": ["other"]}, {"file": ["x"]},
])
def test_data_source_parameters_are_ignored_and_not_echoed(domain, params):
    parsed = url_state.parse({"view": ["overview"], **params}, domain)
    assert not parsed.errors and parsed.spec == FilterSpec()
    assert parsed.notices == ("Ignored 1 unsupported link parameter(s).",)
    value = next(iter(params.values()))[0]
    assert value not in " ".join(parsed.notices) and next(iter(params)) not in " ".join(parsed.notices)


@pytest.mark.parametrize("params,fragment", [
    ({"region": ["Atlantis"]}, "Unknown region"),
    ({"start": ["2023-13-01"]}, "not a valid date"),
    ({"start": ["2019-01-01"]}, "outside the available data"),
    ({"start": ["2023-05-01"], "end": ["2023-01-01"]}, "after its end date"),
    ({"start": ["2023-01-01", "2023-02-01"]}, "conflicting"),
])
def test_invalid_link_values_block(domain, params, fragment):
    parsed = url_state.parse(params, domain)
    assert parsed.blocked and fragment in " ".join(parsed.errors)


def test_untrusted_text_is_neutralized(domain):
    parsed = url_state.parse({"region": ["<script>alert(1)</script>"]}, domain)
    assert "<" not in " ".join(parsed.errors) and parsed.blocked


def test_oversized_link(domain):
    parsed = url_state.parse({"state": ["x" * 500]}, domain)
    assert parsed.blocked and parsed.spec == FilterSpec()
    many = {f"p{i}": ["1"] for i in range(url_state.MAX_PARAMS + 1)}
    assert url_state.parse(many, domain).blocked


def test_long_unsupported_values_are_ignored_not_read(domain):
    parsed = url_state.parse({"data": ["/" + "x" * 500 + ".csv"], "region": ["West"]}, domain)
    assert not parsed.blocked and parsed.spec.regions == ("West",)
    assert parsed.notices == ("Ignored 1 unsupported link parameter(s).",)


def test_unknown_view_falls_back(domain):
    parsed = url_state.parse({"view": ["admin"]}, domain)
    assert parsed.view == "overview" and parsed.notices
