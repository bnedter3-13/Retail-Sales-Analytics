"""Repository hygiene: no personal paths, contact details or secrets in project files."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from .apphelpers import PROJECT_ROOT

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", ".venv", "node_modules"}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".toml", ".json", ".csv", ".cfg", ".ini", ".yml", ".yaml", ".lock", ""}
PATTERNS = {
    "user home path": re.compile(r"(/Users/[A-Za-z0-9._-]+|/home/[a-z0-9._-]+|[A-Z]:\\Users\\)"),
    "email address": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "cloud or API token": re.compile(r"(AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9]{20,}|xox[abp]-)"),
    "secret assignment": re.compile(r"(?i)(password|secret|api_key|token|cookieSecret)\s*[=:]\s*['\"][^'\"]{8,}"),
}
ALLOWED = {"email address": {"noreply@example.com"}}
# THIRD_PARTY_NOTICES.md reproduces upstream license texts verbatim; they name the copyright holders' contact
# addresses, which must not be altered. Only the e-mail check is waived for that file; every other check applies.
ALLOWED_FILES = {"email address": {"THIRD_PARTY_NOTICES.md"}}
SELF = Path(__file__).resolve().relative_to(PROJECT_ROOT)


def project_files():
    for path in sorted(PROJECT_ROOT.rglob("*")):
        rel = path.relative_to(PROJECT_ROOT)
        if rel == SELF:
            continue            # this file defines the patterns; it is covered by the publication content scan
        if path.is_file() and not SKIP_DIRS & set(rel.parts) and path.suffix in TEXT_SUFFIXES:
            yield rel


FILES = list(project_files())


def test_scan_covers_the_project():
    names = {str(p) for p in FILES}
    assert {"app.py", "requirements.txt", "data/demo/synthetic_retail_sales.csv", "requirements/runtime-linux-x86_64.lock",
            "THIRD_PARTY_NOTICES.md", "deploy/render.yaml", ".gitignore"} <= names


@pytest.mark.parametrize("rel", FILES, ids=str)
def test_no_personal_or_secret_content(rel):
    text = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
    for label, pattern in PATTERNS.items():
        if str(rel) in ALLOWED_FILES.get(label, set()):
            continue
        hits = {m.group(0) for m in pattern.finditer(text)} - ALLOWED.get(label, set())
        assert not hits, f"{label} in {rel}: {sorted(hits)[:3]}"


def test_dataset_has_no_personal_fields():
    header = (PROJECT_ROOT / "data/demo/synthetic_retail_sales.csv").read_text(encoding="utf-8").splitlines()[0]
    for word in ("customer", "name", "email", "phone", "address", "postal", "zip", "city"):
        assert word not in header.replace("product_name", ""), word
