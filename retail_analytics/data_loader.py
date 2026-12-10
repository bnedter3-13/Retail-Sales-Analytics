"""Synthetic-only, fail-closed loading of the approved demonstration dataset.

Every call:

1. resolves the fixed package-relative paths ``data/demo/<dataset>`` and ``data/demo/<manifest>``
   (no environment variable, argument from the UI or URL can change them); symbolic links, paths that
   resolve outside ``data/demo`` and non-regular files are rejected;
2. reads the dataset bytes once and checks their SHA-256 against the approved value in
   :mod:`retail_analytics.config` *and* against the manifest, which must also declare the approved
   dataset identity, ``synthetic: true``, the schema version and the column list;
3. parses and validates exactly the bytes that were hashed (no second read).

The validated frame is cached in process memory keyed by the verified SHA-256, so the cache can never
serve data whose checksum has not just been verified; each call returns a deep copy.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import stat
import threading
from pathlib import Path

import pandas as pd

from . import config
from .errors import DatasetIntegrityError, DatasetNotFoundError, DatasetParseError
from .schema import COLUMNS, check_header, validate

_cache: dict[str, pd.DataFrame] = {}
_lock = threading.Lock()


def _regular_file(path: Path, allowed_dir: Path, label: str) -> None:
    """Reject missing files, symbolic links, non-regular files and paths outside ``allowed_dir``."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise DatasetNotFoundError(f"The {label} ({path.name}) is missing. The dashboard only runs with the "
                                   "synthetic demonstration dataset shipped in data/demo/.") from None
    if stat.S_ISLNK(st.st_mode):
        raise DatasetIntegrityError(f"The {label} ({path.name}) is a symbolic link, which is not accepted.")
    if not stat.S_ISREG(st.st_mode):
        raise DatasetNotFoundError(f"The {label} ({path.name}) is not a regular file.")
    try:
        path.resolve(strict=True).relative_to(allowed_dir.resolve(strict=True))
    except (ValueError, OSError):
        raise DatasetIntegrityError(f"The {label} ({path.name}) is outside the approved data folder.") from None
    if st.st_size > config.MAX_DATASET_BYTES:
        raise DatasetIntegrityError(f"The {label} ({path.name}) is larger than allowed.")


def _read_manifest(path: Path) -> dict:
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise DatasetIntegrityError("The dataset manifest is not valid JSON.") from None
    if not isinstance(meta, dict):
        raise DatasetIntegrityError("The dataset manifest has an unexpected structure.")
    return meta


def _check_manifest(meta: dict, digest: str) -> None:
    file_info = meta.get("file") if isinstance(meta.get("file"), dict) else {}
    problems = []
    if meta.get("dataset_id") != config.APPROVED_DATASET_ID:
        problems.append("unexpected dataset identity")
    if meta.get("synthetic") is not True:
        problems.append("the dataset is not declared synthetic")
    if meta.get("schema_version") != config.SCHEMA_VERSION:
        problems.append("unsupported schema version")
    if file_info.get("name") != config.DATASET_FILENAME:
        problems.append("unexpected file name")
    if file_info.get("sha256") != config.APPROVED_DATASET_SHA256:
        problems.append("the manifest checksum is not the approved checksum")
    if digest != config.APPROVED_DATASET_SHA256:
        problems.append("the dataset checksum does not match the approved checksum")
    if meta.get("columns") != list(COLUMNS):
        problems.append("unexpected column list")
    if problems:
        raise DatasetIntegrityError("The demonstration dataset failed its integrity check ("
                                    + "; ".join(problems) + "). No data is shown.")


def _parse(data: bytes) -> pd.DataFrame:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise DatasetParseError("The dataset is not valid UTF-8 text.") from None
    header = next(csv.reader(io.StringIO(text)), None)
    if not header:
        raise DatasetParseError("The dataset is empty (no header row).")
    check_header(header)
    try:
        raw = pd.read_csv(io.StringIO(text), dtype="str", keep_default_na=False, na_filter=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as exc:
        raise DatasetParseError(f"The dataset could not be parsed as CSV ({type(exc).__name__}).") from None
    return validate(raw)


def load_dataset(data_dir: Path | None = None) -> pd.DataFrame:
    """Return the validated synthetic dataset (deep copy) or raise a ``DataLoadError`` subclass.

    ``data_dir`` exists for tests with controlled fixtures; the application never passes it.
    """
    folder = config.DEMO_DATA_DIR if data_dir is None else Path(data_dir)
    if data_dir is None:      # the shipped data folder itself must not be redirected (e.g. by a symlink)
        try:
            folder.resolve(strict=True).relative_to(config.PROJECT_ROOT.resolve(strict=True))
        except (ValueError, OSError):
            raise DatasetIntegrityError("The approved data folder is missing or redirected. No data is shown.") from None
        if any(p.is_symlink() for p in (folder, folder.parent)):
            raise DatasetIntegrityError("The approved data folder is a symbolic link, which is not accepted.")
    dataset, manifest = folder / config.DATASET_FILENAME, folder / config.MANIFEST_FILENAME
    _regular_file(manifest, folder, "dataset manifest")
    _regular_file(dataset, folder, "dataset")
    meta = _read_manifest(manifest)
    data = dataset.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    _check_manifest(meta, digest)
    with _lock:
        cached = _cache.get(digest)
    if cached is None:
        frame = _parse(data)
        if meta.get("row_count") != len(frame):
            raise DatasetIntegrityError("The dataset row count does not match its manifest. No data is shown.")
        with _lock:
            _cache.clear()
            _cache[digest] = frame
        cached = frame
    return cached.copy(deep=True)


def dataset_metadata(data_dir: Path | None = None) -> dict:
    """Manifest fields shown on the methodology page (call after a successful ``load_dataset``)."""
    folder = config.DEMO_DATA_DIR if data_dir is None else Path(data_dir)
    meta = _read_manifest(folder / config.MANIFEST_FILENAME)
    return {k: meta.get(k) for k in ("dataset_id", "schema_version", "seed", "generator", "row_count",
                                      "order_count", "product_count", "date_range", "financial_model")}


def clear_cache() -> None:
    with _lock:
        _cache.clear()
