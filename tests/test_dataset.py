"""Quality validation of the shipped synthetic dataset (computed with the independent reference reader)."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict

from retail_analytics import config, taxonomy
from retail_analytics.schema import COLUMNS

from . import reference as ref


def test_manifest_describes_the_shipped_file():
    meta = json.loads((config.DEMO_DATA_DIR / config.MANIFEST_FILENAME).read_text(encoding="utf-8"))
    data = (config.DEMO_DATA_DIR / config.DATASET_FILENAME).read_bytes()
    assert meta["dataset_id"] == config.APPROVED_DATASET_ID and meta["synthetic"] is True
    assert meta["file"]["sha256"] == hashlib.sha256(data).hexdigest() == config.APPROVED_DATASET_SHA256
    assert meta["columns"] == list(COLUMNS) and meta["column_count"] == len(COLUMNS)
    rows = ref.load_rows()
    assert meta["row_count"] == len(rows)
    assert meta["order_count"] == len({r["order_id"] for r in rows})
    assert meta["product_count"] == len({r["product_id"] for r in rows})
    assert meta["date_range"]["first_order_date"] == min(r["order_date"] for r in rows)
    assert meta["date_range"]["last_order_date"] == max(r["order_date"] for r in rows)
    assert data.startswith(b"order_id,") and b"\r\n" not in data


def test_no_personal_or_customer_columns():
    banned = ("customer", "name_of", "email", "phone", "address", "postal", "zip")
    assert not any(any(b in c for b in banned) for c in COLUMNS)


def test_financial_consistency(rows):
    for r in rows:
        assert r["quantity"] >= 1 and r["unit_price"] > 0 and r["sales"] > 0 and 0 <= r["discount"] < 1
        assert abs(r["sales"] - r["unit_price"] * r["quantity"] * (1 - r["discount"])) <= 0.005 + 1e-9
        assert abs(r["profit"] - (r["sales"] - r["unit_cost"] * r["quantity"])) <= 0.010 + 1e-9


def test_relationships_and_order_level_consistency(rows):
    orders, products = defaultdict(set), defaultdict(set)
    for r in rows:
        assert taxonomy.STATE_TO_REGION[r["state"]] == r["region"]
        assert taxonomy.SUBCATEGORY_TO_CATEGORY[r["subcategory"]] == r["category"]
        orders[r["order_id"]].add((r["order_date"], r["segment"], r["region"], r["state"]))
        products[r["product_id"]].add((r["product_name"], r["category"], r["subcategory"]))
    assert all(len(v) == 1 for v in orders.values())
    assert all(len(v) == 1 for v in products.values())
    keys = Counter((r["order_id"], r["order_line"]) for r in rows)
    assert max(keys.values()) == 1


def test_no_exact_duplicate_rows(rows):
    counts = Counter(tuple(sorted((k, str(v)) for k, v in r.items())) for r in rows)
    assert max(counts.values()) == 1


def test_coverage(rows):
    months = {(r["date"].year, r["date"].month) for r in rows}
    assert len(months) == 48 and min(months) == (2021, 1) and max(months) == (2024, 12)
    assert {r["segment"] for r in rows} == set(taxonomy.SEGMENTS)
    assert {r["category"] for r in rows} == set(taxonomy.CATEGORIES)
    assert {r["subcategory"] for r in rows} == set(taxonomy.SUBCATEGORY_TO_CATEGORY)
    assert {r["region"] for r in rows} == set(taxonomy.REGIONS)
    assert {r["state"] for r in rows} == set(taxonomy.STATE_TO_REGION)            # 50 states + DC
    assert {ref.discount_band(r["discount"]) for r in rows} == set(taxonomy.DISCOUNT_BANDS)
    assert 10_000 <= len(rows) <= 15_000


def test_positive_and_negative_profitability(rows):
    assert any(r["profit"] < 0 for r in rows) and any(r["profit"] > 0 for r in rows)
    total = ref.kpis(rows)
    assert total["total_profit"] > 0 and not math.isnan(total["profit_margin_pct"])


def test_multiple_lines_per_order(rows):
    per_order = Counter(r["order_id"] for r in rows)
    assert max(per_order.values()) > 1 and min(per_order.values()) == 1
