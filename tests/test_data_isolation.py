"""Fail-closed, synthetic-only loading: integrity checks, overrides and path handling."""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import os

import pytest

from retail_analytics import config, data_loader
from retail_analytics.errors import (DataLoadError, DatasetIntegrityError, DatasetNotFoundError, DatasetParseError,
                                     SchemaValidationError)


def _rewrite_manifest(folder, **changes):
    path = folder / config.MANIFEST_FILENAME
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta.update(changes)
    path.write_text(json.dumps(meta), encoding="utf-8")


def test_approved_dataset_loads(demo_copy):
    frame = data_loader.load_dataset(demo_copy)
    assert len(frame) == json.loads((demo_copy / config.MANIFEST_FILENAME).read_text())["row_count"]


def test_default_location_is_package_relative():
    assert config.DEMO_DATA_DIR == config.PROJECT_ROOT / "data" / "demo"
    assert data_loader.load_dataset().shape[0] > 0


def test_missing_dataset(demo_copy):
    (demo_copy / config.DATASET_FILENAME).unlink()
    with pytest.raises(DatasetNotFoundError):
        data_loader.load_dataset(demo_copy)


def test_missing_manifest(demo_copy):
    (demo_copy / config.MANIFEST_FILENAME).unlink()
    with pytest.raises(DatasetNotFoundError):
        data_loader.load_dataset(demo_copy)


@pytest.mark.parametrize("content", [b"", b"order_id\n", b"\xff\xfe not utf-8", b"a,b\n1,2\n"])
def test_empty_malformed_or_foreign_content_fails_integrity(demo_copy, content):
    (demo_copy / config.DATASET_FILENAME).write_bytes(content)
    with pytest.raises(DatasetIntegrityError):
        data_loader.load_dataset(demo_copy)


def test_altered_contents_fail_even_with_a_matching_manifest(demo_copy):
    path = demo_copy / config.DATASET_FILENAME
    data = path.read_bytes().replace(b",Enterprise,", b",Individual,", 1)
    path.write_bytes(data)
    _rewrite_manifest(demo_copy, file={"name": config.DATASET_FILENAME, "sha256": hashlib.sha256(data).hexdigest()})
    with pytest.raises(DatasetIntegrityError):
        data_loader.load_dataset(demo_copy)


@pytest.mark.parametrize("changes", [
    {"synthetic": False}, {"dataset_id": "another-dataset"}, {"schema_version": "9.9"},
    {"columns": ["order_id"]}, {"file": {"name": "synthetic_retail_sales.csv", "sha256": "0" * 64}},
])
def test_invalid_manifest_fields(demo_copy, changes):
    _rewrite_manifest(demo_copy, **changes)
    with pytest.raises(DatasetIntegrityError):
        data_loader.load_dataset(demo_copy)


@pytest.mark.parametrize("text", ["not json", "[1, 2]", "{"])
def test_unparseable_manifest(demo_copy, text):
    (demo_copy / config.MANIFEST_FILENAME).write_text(text, encoding="utf-8")
    with pytest.raises(DatasetIntegrityError):
        data_loader.load_dataset(demo_copy)


def test_symlinked_dataset_is_rejected(demo_copy, tmp_path):
    outside = tmp_path / "outside.csv"
    os.replace(demo_copy / config.DATASET_FILENAME, outside)
    (demo_copy / config.DATASET_FILENAME).symlink_to(outside)
    with pytest.raises(DatasetIntegrityError):
        data_loader.load_dataset(demo_copy)


def test_directory_in_place_of_dataset(demo_copy):
    (demo_copy / config.DATASET_FILENAME).unlink()
    (demo_copy / config.DATASET_FILENAME).mkdir()
    with pytest.raises(DatasetNotFoundError):
        data_loader.load_dataset(demo_copy)


def test_oversized_file_is_refused_before_reading(demo_copy, monkeypatch):
    monkeypatch.setattr(config, "MAX_DATASET_BYTES", 1000)
    with pytest.raises(DatasetIntegrityError):
        data_loader.load_dataset(demo_copy)


@pytest.mark.parametrize("name", ["DATA_PATH", "DATASET_PATH", "RETAIL_DATA_PATH", "RETAIL_ANALYTICS_DATA",
                                  "STREAMLIT_DATA_PATH", "DATA_MODE"])
def test_environment_overrides_are_ignored(name, monkeypatch, tmp_path):
    other = tmp_path / "other.csv"
    other.write_text("order_id\nX\n", encoding="utf-8")
    monkeypatch.setenv(name, str(other))
    data_loader.clear_cache()
    frame = data_loader.load_dataset()
    assert len(frame) > 1000


def test_loader_has_no_environment_or_user_path_inputs():
    forbidden = {"environ", "environb", "getenv", "getenvb", "putenv", "expanduser", "home", "cwd", "argv"}
    for module in (data_loader, config):
        tree = ast.parse(inspect.getsource(module))       # code only: docstrings may describe the rule
        used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        used |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        used |= {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
        assert not (used & forbidden), (module.__name__, used & forbidden)
    signature = inspect.signature(data_loader.load_dataset)
    assert list(signature.parameters) == ["data_dir"]     # test hook only; the app never passes it


def test_cache_cannot_serve_unverified_data(demo_copy):
    data_loader.load_dataset(demo_copy)                     # populate the cache
    path = demo_copy / config.DATASET_FILENAME
    path.write_bytes(path.read_bytes()[:-200])
    with pytest.raises(DatasetIntegrityError):
        data_loader.load_dataset(demo_copy)


def test_returned_frames_are_independent_copies(demo_copy):
    a = data_loader.load_dataset(demo_copy)
    a.loc[a.index[0], "sales"] = -1.0
    b = data_loader.load_dataset(demo_copy)
    assert b.loc[b.index[0], "sales"] > 0


def test_error_messages_do_not_reveal_paths(demo_copy):
    (demo_copy / config.DATASET_FILENAME).unlink()
    with pytest.raises(DataLoadError) as info:
        data_loader.load_dataset(demo_copy)
    assert str(demo_copy) not in str(info.value) and "/" not in str(info.value).replace("data/demo/", "")


def test_schema_errors_are_reported_for_invalid_synthetic_content():
    import pandas as pd

    from retail_analytics.schema import COLUMNS, validate
    raw = pd.DataFrame([["ORD-000001", "1", "2021-02-30", "Retail", "West", "Texas", "Electronics", "Audio",
                         "EC-AUD-101", "X", "10.00", "0", "1.50", "-1", "4.00", "2.00"]], columns=list(COLUMNS))
    with pytest.raises(SchemaValidationError) as info:
        validate(raw)
    assert {"invalid_dates", "invalid_domain", "out_of_range", "inconsistent_values"} <= info.value.codes


@pytest.mark.parametrize("data", [b"\xff\xfe", b"", b"order_id,order_id\n"])
def test_parser_rejects_non_utf8_empty_and_bad_headers(data):
    with pytest.raises((DatasetParseError, SchemaValidationError)):
        data_loader._parse(data)
