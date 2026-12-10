"""Application identity, package-relative paths and the approved demonstration dataset.

Trust boundary
--------------
The application accepts exactly one data source: the synthetic CSV shipped in ``data/demo/``. Its
SHA-256 is fixed below (trusted metadata that ships with the code) and must also match the dataset
manifest. A matching checksum proves the file is the approved one *relative to this code*; it does not
authenticate the package itself against someone who can change both the code and the data.

No environment variable, URL parameter, upload or user input can select another data source.
"""

from __future__ import annotations

from pathlib import Path

# retail_analytics/config.py -> parents[0] = retail_analytics, parents[1] = project root
PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
DEMO_DATA_DIR: Path = PROJECT_ROOT / "data" / "demo"
DATASET_FILENAME = "synthetic_retail_sales.csv"
MANIFEST_FILENAME = "synthetic_dataset_manifest.json"

APPROVED_DATASET_ID = "retail-sales-analytics-synthetic-demo"
APPROVED_DATASET_SHA256 = "1b350f93acefb61098f4562f4fa235c0997bf2a7a4f23d65938f2656cea12fc2"
SCHEMA_VERSION = "1.0"
MAX_DATASET_BYTES = 20 * 1024 * 1024    # refuse unexpectedly large files before reading them

APP_TITLE = "Retail Sales Analytics"
APP_SUBTITLE = "Interactive Retail Sales and Profitability Dashboard"
SYNTHETIC_NOTICE = "Synthetic demonstration data — not real transactions."
