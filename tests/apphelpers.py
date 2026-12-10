"""Helpers for tests that run the Streamlit app headlessly (streamlit.testing) or in a separate interpreter."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP = PROJECT_ROOT / "app.py"
_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".DS_Store")

# Run inside a fresh interpreter: render the app once and report what a visitor would see.
PROBE = r"""
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
if len(sys.argv) > 2:                       # optional: a package to import before the app runs
    sys.path.insert(0, sys.argv[2]); import retail_analytics; sys.path.pop(0)
from streamlit.testing.v1 import AppTest
at = AppTest.from_file(str(root / "app.py"), default_timeout=90)
at.run()
mods = {name: getattr(m, "__file__", None) for name, m in list(sys.modules.items())}
allowed = [str(root.resolve()), str(Path(sys.prefix).resolve()), str(Path(sys.base_prefix).resolve())]
outside = sorted(n for n, f in mods.items() if f and not any(str(Path(f).resolve()).startswith(a) for a in allowed))
pkg = sys.modules.get("retail_analytics")
print("@@" + json.dumps({
    "exceptions": [str(e.value) for e in at.exception], "errors": [e.value for e in at.error],
    "warnings": [w.value for w in at.warning], "info": [i.value for i in at.info],
    "titles": [t.value for t in at.title], "metrics": len(at.metric),
    "package": getattr(pkg, "__file__", None), "outside_modules": outside,
}))
"""


def copy_project(dest: Path, *, include_data: bool = True) -> Path:
    """An independent copy of the runnable application (app, package, configuration, demo data)."""
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(APP, dest / "app.py")
    shutil.copytree(PROJECT_ROOT / "retail_analytics", dest / "retail_analytics", ignore=_IGNORE)
    shutil.copytree(PROJECT_ROOT / ".streamlit", dest / ".streamlit", ignore=_IGNORE)
    (dest / "data" / "demo").mkdir(parents=True)
    if include_data:
        for f in (PROJECT_ROOT / "data" / "demo").iterdir():
            shutil.copy2(f, dest / "data" / "demo" / f.name)
    return dest


def run_probe(root: Path, cwd: Path, *, preload: Path | None = None, isolated: bool = True,
              extra_env: dict | None = None) -> dict:
    env = {"PATH": "/usr/bin:/bin", "HOME": str(cwd), "PYTHONDONTWRITEBYTECODE": "1", "LANG": "en_US.UTF-8",
           **(extra_env or {})}
    flags = ["-B", "-I"] if isolated else ["-B"]
    args = [sys.executable, *flags, "-c", PROBE, str(root)] + ([str(preload)] if preload else [])
    proc = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=300)
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("@@")), None)
    assert line, f"probe failed (exit {proc.returncode}): {proc.stderr[-2000:]}"
    return json.loads(line[2:])


def visible_text(result: dict) -> str:
    return " ".join(result["errors"] + result["warnings"] + result["info"] + result["titles"])

