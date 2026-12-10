"""Shared fixtures. The approved dataset is loaded once per test session."""

from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path

import pytest

from retail_analytics import config, data_loader
from retail_analytics.filters import FilterDomain

from . import reference as ref

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def frame():
    return data_loader.load_dataset()


@pytest.fixture(scope="session")
def domain(frame):
    return FilterDomain.from_frame(frame)


@pytest.fixture(scope="session")
def rows():
    return ref.load_rows()


@pytest.fixture()
def demo_copy(tmp_path) -> Path:
    """A private copy of data/demo for negative tests (the shipped files are never modified)."""
    folder = tmp_path / "demo"
    folder.mkdir()
    for name in (config.DATASET_FILENAME, config.MANIFEST_FILENAME):
        shutil.copy2(config.DEMO_DATA_DIR / name, folder / name)
    data_loader.clear_cache()
    yield folder
    data_loader.clear_cache()


def d(text: str) -> dt.date:
    return dt.date.fromisoformat(text)
