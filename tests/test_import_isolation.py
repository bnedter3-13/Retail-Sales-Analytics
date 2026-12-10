"""The application runs from any copy of the project, independent of the working directory and sys.path.

Each case starts a separate interpreter so that module caches and paths of this test process cannot leak in.
"""

from __future__ import annotations

from .apphelpers import copy_project, run_probe, visible_text


def _fake_package(folder):
    pkg = folder / "retail_analytics"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('__version__ = "0.0.0-fake"\n', encoding="utf-8")
    return folder


def test_independent_copy_runs_from_unrelated_working_directory(tmp_path):
    root = copy_project(tmp_path / "copy")
    cwd = tmp_path / "elsewhere"
    cwd.mkdir()
    result = run_probe(root, cwd)
    assert not result["exceptions"] and not result["errors"] and result["metrics"] == 6
    assert result["package"].startswith(str(root.resolve()))
    assert result["outside_modules"] == []      # only this copy, the interpreter and its installed packages


def test_conflicting_pythonpath_does_not_replace_the_project_package(tmp_path):
    root = copy_project(tmp_path / "copy")
    fake = _fake_package(tmp_path / "fake")
    cwd = tmp_path / "elsewhere"
    cwd.mkdir()
    result = run_probe(root, cwd, isolated=False, extra_env={"PYTHONPATH": str(fake)})
    assert not result["exceptions"] and result["metrics"] == 6
    assert result["package"].startswith(str(root.resolve()))


def test_foreign_package_already_imported_stops_the_app(tmp_path):
    root = copy_project(tmp_path / "copy")
    fake = _fake_package(tmp_path / "fake")
    result = run_probe(root, tmp_path, preload=fake)
    assert result["metrics"] == 0 and not result["exceptions"]
    assert "not loaded from this project folder" in visible_text(result)


def test_copy_without_dataset_never_falls_back_to_another_location(tmp_path):
    root = copy_project(tmp_path / "copy", include_data=False)
    result = run_probe(root, tmp_path, isolated=False,
                       extra_env={"DATA_PATH": str(tmp_path), "RETAIL_DATA_PATH": str(tmp_path)})
    assert result["metrics"] == 0 and "is not available" in visible_text(result)
