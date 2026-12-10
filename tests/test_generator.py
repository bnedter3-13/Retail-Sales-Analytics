"""The synthetic-data generator: determinism, seeds, safe output handling, independence."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import socket
from pathlib import Path

import pytest

from retail_analytics import config, taxonomy

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "generate_synthetic_data.py"


@pytest.fixture(scope="module")
def gen():
    spec = importlib.util.spec_from_file_location("generate_synthetic_data", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def default_rows(gen):
    return gen.generate(gen.DEFAULT_SEED)[0]


def test_default_seed_reproduces_the_shipped_dataset(gen, default_rows):
    assert hashlib.sha256(gen.to_csv_bytes(default_rows)).hexdigest() == config.APPROVED_DATASET_SHA256


def test_same_seed_is_deterministic_and_other_seed_differs(gen, default_rows):
    again = gen.generate(gen.DEFAULT_SEED)[0]
    other = gen.generate(7)[0]
    assert gen.to_csv_bytes(again) == gen.to_csv_bytes(default_rows)
    assert gen.to_csv_bytes(other) != gen.to_csv_bytes(default_rows)


def test_generation_needs_no_network(gen, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    rows, stats = gen.generate(11)
    assert stats["rows"] == len(rows) > 0


def test_generator_uses_only_the_standard_library_and_no_external_data():
    source = SCRIPT.read_text(encoding="utf-8")
    imports = set(re.findall(r"^(?:from|import) ([a-zA-Z_]+)", source, re.M))
    assert imports <= {"__future__", "argparse", "bisect", "calendar", "csv", "datetime", "hashlib", "io", "json",
                       "math", "os", "platform", "random", "sys", "tempfile", "pathlib"}
    assert "read_csv" not in source and "urlopen" not in source and "requests" not in source


def test_generator_taxonomy_matches_the_package(gen):
    assert {c: set(subs) for c, (_code, subs) in gen.CATALOG.items()} == {c: set(s) for c, s in taxonomy.CATEGORIES.items()}
    assert set(gen.SEGMENTS) == set(taxonomy.SEGMENTS)
    assert {s: r for s, (r, _w) in gen.STATES.items()} == taxonomy.STATE_TO_REGION


def test_cli_writes_csv_and_manifest(gen, tmp_path):
    out = tmp_path / "data.csv"
    assert gen.main(["--seed", "5", "--output", str(out)]) == 0
    meta = json.loads((tmp_path / "synthetic_dataset_manifest.json").read_text(encoding="utf-8"))
    assert meta["synthetic"] is True and meta["seed"] == 5
    assert meta["file"]["sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert meta["generator"]["sha256"] == hashlib.sha256(SCRIPT.read_bytes()).hexdigest()
    assert str(tmp_path) not in json.dumps(meta)            # no local absolute paths in the manifest


def test_cli_refuses_to_overwrite_without_flag(gen, tmp_path):
    out = tmp_path / "data.csv"
    gen.main(["--output", str(out), "--seed", "3"])
    before = out.read_bytes()
    with pytest.raises(SystemExit):
        gen.main(["--output", str(out), "--seed", "4"])
    assert out.read_bytes() == before
    assert gen.main(["--output", str(out), "--seed", "4", "--overwrite"]) == 0
    assert out.read_bytes() != before


def test_cli_never_replaces_unrelated_files(gen, tmp_path):
    out = tmp_path / "notes.csv"
    out.write_text("name,value\nkeep,1\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        gen.main(["--output", str(out), "--overwrite"])
    assert out.read_text(encoding="utf-8") == "name,value\nkeep,1\n"
    manifest = tmp_path / "other.json"
    manifest.write_text('{"something": "else"}', encoding="utf-8")
    with pytest.raises(SystemExit):
        gen.main(["--output", str(tmp_path / "x.csv"), "--manifest", str(manifest), "--overwrite"])
    assert manifest.read_text(encoding="utf-8") == '{"something": "else"}'


def test_cli_rejects_symlink_and_wrong_suffix(gen, tmp_path):
    target = tmp_path / "real.csv"
    target.write_text("x", encoding="utf-8")
    link = tmp_path / "link.csv"
    link.symlink_to(target)
    with pytest.raises(SystemExit):
        gen.main(["--output", str(link), "--overwrite"])
    with pytest.raises(SystemExit):
        gen.main(["--output", str(tmp_path / "data.txt")])
    assert target.read_text(encoding="utf-8") == "x"
