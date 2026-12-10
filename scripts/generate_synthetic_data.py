"""Generate the synthetic retail demonstration dataset used by Retail Sales Analytics.

The dataset is entirely synthetic. Every product, price, cost, order and probability below is an
explicit, documented assumption made for this project; no external or real transaction data is read,
sampled or used to fit any parameter. The generator uses only the Python standard library and makes
no network access.

Usage (from the project root)::

    python scripts/generate_synthetic_data.py --output data/demo/synthetic_retail_sales.csv

Options:
    --seed N       random seed (default: 20240101)
    --output PATH  CSV file to write (required)
    --manifest P   manifest to write (default: synthetic_dataset_manifest.json next to the CSV)
    --overwrite    replace an existing *generated* dataset/manifest (unrelated files are never replaced)

Determinism: all randomness comes from one ``random.Random(seed)`` instance and only its
``random()`` method (Mersenne Twister), consumed in a fixed order. With the same seed and the same
Python/platform the output is byte-identical; identity across other Python versions or platforms is
expected but only guaranteed where it has been tested (see docs/DATA.md).
"""

from __future__ import annotations

import argparse
import bisect
import calendar
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
import platform
import random
import sys
import tempfile
from pathlib import Path

GENERATOR_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0"
DATASET_ID = "retail-sales-analytics-synthetic-demo"
DEFAULT_SEED = 20240101
START_YEAR, END_YEAR = 2021, 2024          # four complete calendar years

COLUMNS = ("order_id", "order_line", "order_date", "segment", "region", "state", "category",
           "subcategory", "product_id", "product_name", "unit_price", "quantity", "discount",
           "sales", "unit_cost", "profit")

# ----------------------------------------------------------------------------- geography
# U.S. Census Bureau regions (a standard public classification) and approximate state population
# in millions (rounded), used only as relative demand weights.
STATES: dict[str, tuple[str, float]] = {
    # Northeast
    "Connecticut": ("Northeast", 3.6), "Maine": ("Northeast", 1.4), "Massachusetts": ("Northeast", 7.0),
    "New Hampshire": ("Northeast", 1.4), "Rhode Island": ("Northeast", 1.1), "Vermont": ("Northeast", 0.6),
    "New Jersey": ("Northeast", 9.3), "New York": ("Northeast", 20.2), "Pennsylvania": ("Northeast", 13.0),
    # Midwest
    "Illinois": ("Midwest", 12.8), "Indiana": ("Midwest", 6.8), "Michigan": ("Midwest", 10.1),
    "Ohio": ("Midwest", 11.8), "Wisconsin": ("Midwest", 5.9), "Iowa": ("Midwest", 3.2), "Kansas": ("Midwest", 2.9),
    "Minnesota": ("Midwest", 5.7), "Missouri": ("Midwest", 6.2), "Nebraska": ("Midwest", 2.0),
    "North Dakota": ("Midwest", 0.8), "South Dakota": ("Midwest", 0.9),
    # South
    "Delaware": ("South", 1.0), "District of Columbia": ("South", 0.7), "Florida": ("South", 21.5),
    "Georgia": ("South", 10.7), "Maryland": ("South", 6.2), "North Carolina": ("South", 10.4),
    "South Carolina": ("South", 5.1), "Virginia": ("South", 8.6), "West Virginia": ("South", 1.8),
    "Alabama": ("South", 5.0), "Kentucky": ("South", 4.5), "Mississippi": ("South", 3.0),
    "Tennessee": ("South", 6.9), "Arkansas": ("South", 3.0), "Louisiana": ("South", 4.7),
    "Oklahoma": ("South", 4.0), "Texas": ("South", 29.1),
    # West
    "Arizona": ("West", 7.2), "Colorado": ("West", 5.8), "Idaho": ("West", 1.8), "Montana": ("West", 1.1),
    "Nevada": ("West", 3.1), "New Mexico": ("West", 2.1), "Utah": ("West", 3.3), "Wyoming": ("West", 0.6),
    "Alaska": ("West", 0.7), "California": ("West", 39.5), "Hawaii": ("West", 1.5), "Oregon": ("West", 4.2),
    "Washington": ("West", 7.7),
}

# ----------------------------------------------------------------------------- taxonomy and catalog
# category -> (category code, {subcategory: (subcategory code, cost ratio, [(base product, list price USD)])})
# The cost ratio is the assumed unit cost as a share of the list price (lower = higher gross margin).
CATALOG: dict[str, tuple[str, dict[str, tuple[str, float, list[tuple[str, float]]]]]] = {
    "Electronics": ("EC", {
        "Computers": ("CMP", 0.86, [("Laptop 14-inch", 749), ("Laptop 16-inch", 1099), ("Desktop Tower", 899),
                                    ("Mini Desktop", 549), ("Tablet 10-inch", 329), ("Monitor 24-inch", 179),
                                    ("Monitor 27-inch", 299)]),
        "Computer Accessories": ("ACC", 0.60, [("Wireless Mouse", 24), ("Mechanical Keyboard", 79),
                                               ("USB-C Hub", 39), ("Laptop Stand", 34), ("Webcam 1080p", 59),
                                               ("External SSD 1TB", 99), ("Docking Station", 149)]),
        "Audio": ("AUD", 0.68, [("Wireless Earbuds", 89), ("Over-Ear Headphones", 149), ("Bluetooth Speaker", 69),
                                ("Soundbar", 199), ("Conference Speakerphone", 119)]),
        "Smart Devices": ("SMD", 0.70, [("Smart Plug 2-Pack", 29), ("Smart Thermostat", 169),
                                        ("Video Doorbell", 129), ("Fitness Tracker", 79),
                                        ("Smart Display 8-inch", 109), ("Indoor Security Camera", 89)]),
    }),
    "Home & Living": ("HL", {
        "Home Furniture": ("FUR", 0.70, [("Accent Chair", 249), ("Five-Shelf Bookcase", 179), ("Coffee Table", 199),
                                         ("Console Table", 159), ("Dining Chair Pair", 219), ("Standing Desk", 429)]),
        "Lighting": ("LGT", 0.62, [("LED Floor Lamp", 89), ("Adjustable Desk Lamp", 39), ("Pendant Light", 119),
                                   ("Outdoor String Lights", 25), ("Smart Bulb 4-Pack", 45)]),
        "Kitchenware": ("KIT", 0.60, [("Chef Knife 8-inch", 59), ("Cookware Set 10-Piece", 229),
                                      ("Nonstick Skillet", 39), ("Glass Food Container Set", 34),
                                      ("Electric Kettle", 49), ("Pour-Over Coffee Set", 44)]),
        "Home Storage": ("STO", 0.58, [("Fabric Storage Bins", 29), ("Closet Organizer", 89),
                                       ("Three-Tier Rolling Cart", 49), ("Shoe Rack", 39),
                                       ("Under-Bed Storage Box", 27)]),
    }),
    "Office & Stationery": ("OS", {
        "Paper Products": ("PAP", 0.70, [("Copy Paper Case", 54), ("Spiral Notebook 5-Pack", 14),
                                         ("Sticky Notes 12-Pack", 11), ("Ruled Pads 6-Pack", 13),
                                         ("Card Stock 250 Sheets", 18)]),
        "Writing Tools": ("WRT", 0.55, [("Gel Pens 12-Pack", 12), ("Fountain Pen", 39), ("Highlighters 10-Pack", 9),
                                        ("Mechanical Pencils 6-Pack", 8), ("Whiteboard Markers 8-Pack", 11)]),
        "Office Equipment": ("OEQ", 0.76, [("Laser Printer", 229), ("Document Scanner", 289),
                                           ("Cross-Cut Shredder", 129), ("Label Maker", 49),
                                           ("Desktop Calculator", 19), ("Thermal Laminator", 59)]),
    }),
    "Lifestyle": ("LS", {
        "Sports": ("SPT", 0.62, [("Yoga Mat", 34), ("Adjustable Dumbbells", 249), ("Resistance Band Set", 24),
                                 ("Insulated Water Bottle", 29), ("Running Belt", 22)]),
        "Travel Accessories": ("TRV", 0.60, [("Carry-On Suitcase", 179), ("Packing Cube Set", 32),
                                             ("Travel Neck Pillow", 26), ("Passport Wallet", 24),
                                             ("Weekender Bag", 89)]),
        "Personal Accessories": ("PER", 0.56, [("Bifold Wallet", 49), ("Polarized Sunglasses", 69),
                                               ("Analog Watch", 129), ("Commuter Backpack", 79),
                                               ("Compact Umbrella", 24)]),
    }),
}
TIERS = (("Essential", 1.00, 0.50), ("Plus", 1.30, 0.32), ("Pro", 1.70, 0.18))   # (name, price factor, popularity)

SEGMENTS = {"Individual": 0.56, "Small Business": 0.30, "Enterprise": 0.14}     # share of orders
# Category demand by segment (each row sums to 1).
CATEGORY_MIX = {
    "Individual": {"Electronics": 0.30, "Home & Living": 0.28, "Office & Stationery": 0.17, "Lifestyle": 0.25},
    "Small Business": {"Electronics": 0.30, "Home & Living": 0.15, "Office & Stationery": 0.40, "Lifestyle": 0.15},
    "Enterprise": {"Electronics": 0.34, "Home & Living": 0.10, "Office & Stationery": 0.48, "Lifestyle": 0.08},
}
EXTRA_LINES_MEAN = {"Individual": 0.9, "Small Business": 1.5, "Enterprise": 2.3}  # lines per order = 1 + Poisson
MAX_LINES = 9

# ----------------------------------------------------------------------------- demand and pricing
BASE_ORDERS_PER_MONTH = 105
SEASON = (0.80, 0.82, 0.97, 0.93, 0.98, 0.95, 1.00, 1.10, 1.03, 1.01, 1.30, 1.42)   # Jan..Dec
YEAR_DEMAND = {2021: 1.00, 2022: 1.13, 2023: 1.07, 2024: 1.22}
PRICE_INDEX = {2021: 1.00, 2022: 1.04, 2023: 1.07, 2024: 1.08}   # list-price inflation
DEMAND_NOISE_SD = 0.06

# ----------------------------------------------------------------------------- discounts
DISCOUNT_BASE = {"Individual": 0.28, "Small Business": 0.40, "Enterprise": 0.55}     # P(line discounted)
PROMO_MONTH = {1: 1.20, 7: 1.25, 11: 1.60, 12: 1.50}                                 # seasonal promotions
REGION_PROMO = {"South": 1.12, "West": 1.00, "Midwest": 0.96, "Northeast": 0.90}
SUBCATEGORY_PROMO = {"Home Furniture": 1.30, "Computers": 1.15, "Lighting": 1.10, "Travel Accessories": 1.10,
                     "Personal Accessories": 1.10, "Paper Products": 0.80, "Writing Tools": 0.80}
YEAR_PROMO = {2021: 1.00, 2022: 1.00, 2023: 1.35, 2024: 1.05}
DISCOUNT_LEVELS = {   # distribution of the discount level given that a line is discounted
    "Individual": ((0.05, 0.20), (0.10, 0.25), (0.15, 0.18), (0.20, 0.15), (0.25, 0.07), (0.30, 0.07),
                   (0.40, 0.05), (0.50, 0.03)),
    "Small Business": ((0.05, 0.15), (0.10, 0.25), (0.15, 0.22), (0.20, 0.18), (0.25, 0.08), (0.30, 0.07),
                       (0.40, 0.03), (0.50, 0.02)),
    "Enterprise": ((0.05, 0.08), (0.10, 0.22), (0.15, 0.25), (0.20, 0.22), (0.25, 0.12), (0.30, 0.08),
                   (0.40, 0.02), (0.50, 0.01)),
}
CLEARANCE = ((0.30, 0.40), (0.40, 0.35), (0.50, 0.25))   # January clearance of Home & Living stock
CLEARANCE_SHARE = 0.35

# ----------------------------------------------------------------------------- quantities
QTY = {"Individual": (1, 0.60, 6), "Small Business": (1, 0.35, 12), "Enterprise": (2, 0.18, 30)}  # (min, p, cap)
BULKY = {"Computers", "Home Furniture", "Office Equipment"}            # quantity caps per segment below
BULKY_CAP = {"Individual": 2, "Small Business": 4, "Enterprise": 8}
BULK_SUPPLIES = {"Paper Products", "Writing Tools"}                    # businesses often buy in bulk

ASSUMPTIONS = {
    "sales": "unit_price x quantity x (1 - discount), rounded to cents",
    "unit_cost": "unit_price x subcategory cost ratio x product factor U(0.94, 1.06) x line factor U(0.98, 1.02)",
    "profit": "sales - unit_cost x quantity (cost rounded to cents), rounded to cents",
    "unit_price": "list price x tier factor x annual price index",
    "loss_making_lines": "arise naturally when the discount exceeds the line's gross margin",
}


class Rng:
    """Thin wrapper that uses only ``random.Random.random()`` so the stream is easy to reason about."""

    def __init__(self, seed: int):
        self._r = random.Random(seed)

    def u(self) -> float:
        return self._r.random()

    def uniform(self, a: float, b: float) -> float:
        return a + (b - a) * self.u()

    def normal(self) -> float:                       # Box-Muller (one value per call)
        u1 = 1.0 - self.u()
        return math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * self.u())

    def poisson(self, lam: float) -> int:            # Knuth; lam is small here
        limit, k, p = math.exp(-lam), 0, 1.0
        while True:
            p *= self.u()
            if p <= limit:
                return k
            k += 1

    def geometric(self, p: float) -> int:            # failures before the first success
        return int(math.log(1.0 - self.u()) / math.log(1.0 - p))

    def choice(self, items: list, cum: list[float]):
        return items[bisect.bisect_right(cum, self.u() * cum[-1])]


def cumulative(weights) -> list[float]:
    out, total = [], 0.0
    for w in weights:
        total += w
        out.append(total)
    return out


def build_catalog(rng: Rng) -> list[dict]:
    products = []
    for category, (ccode, subs) in CATALOG.items():
        for subcategory, (scode, cost_ratio, bases) in subs.items():
            number = 100
            for base, price in bases:
                for tier, factor, popularity in TIERS:
                    number += 1
                    products.append({
                        "product_id": f"{ccode}-{scode}-{number}",
                        "product_name": f"{tier} {base}",
                        "category": category, "subcategory": subcategory,
                        "list_price": round(price * factor, 2),
                        "cost_ratio": cost_ratio * rng.uniform(0.94, 1.06),
                        "popularity": popularity * rng.uniform(0.6, 1.4),
                    })
    return products


def money(x: float) -> float:
    return round(x + 0.0, 2)


def generate(seed: int) -> tuple[list[tuple], dict]:
    rng = Rng(seed)
    products = build_catalog(rng)
    by_category: dict[str, tuple[list[dict], list[float]]] = {}
    for category in CATALOG:
        items = [p for p in products if p["category"] == category]
        by_category[category] = (items, cumulative(p["popularity"] for p in items))
    states = list(STATES)
    state_cum = cumulative(STATES[s][1] for s in states)
    segs = list(SEGMENTS)
    seg_cum = cumulative(SEGMENTS.values())

    orders = []   # (date, sequence, segment, state, lines)
    seq = 0
    for year in range(START_YEAR, END_YEAR + 1):
        for month in range(1, 13):
            expected = BASE_ORDERS_PER_MONTH * SEASON[month - 1] * YEAR_DEMAND[year]
            n_orders = max(1, int(round(expected * (1.0 + DEMAND_NOISE_SD * rng.normal()))))
            days = calendar.monthrange(year, month)[1]
            for _ in range(n_orders):
                seg = rng.choice(segs, seg_cum)
                day = 1 + int(rng.u() * days)
                if seg != "Individual":           # businesses mostly order on weekdays
                    for _retry in range(3):
                        if dt.date(year, month, day).weekday() < 5 or rng.u() < 0.3:
                            break
                        day = 1 + int(rng.u() * days)
                state = rng.choice(states, state_cum)
                n_lines = min(MAX_LINES, 1 + rng.poisson(EXTRA_LINES_MEAN[seg]))
                mix = CATEGORY_MIX[seg]
                cat_cum = cumulative(mix.values())
                chosen, used = [], set()
                for _l in range(n_lines):
                    for _try in range(10):
                        category = rng.choice(list(mix), cat_cum)
                        items, cum = by_category[category]
                        product = rng.choice(items, cum)
                        if product["product_id"] not in used:
                            break
                    if product["product_id"] in used:
                        continue
                    used.add(product["product_id"])
                    chosen.append(product)
                seq += 1
                orders.append((dt.date(year, month, day), seq, seg, state, chosen))
    orders.sort(key=lambda o: (o[0], o[1]))

    rows = []
    for number, (date, _seq, seg, state, chosen) in enumerate(orders, start=1):
        region = STATES[state][0]
        year, month = date.year, date.month
        for line_no, p in enumerate(chosen, start=1):
            sub = p["subcategory"]
            q_min, q_p, q_cap = QTY[seg]
            qty = q_min + rng.geometric(q_p)
            if sub in BULK_SUPPLIES and seg != "Individual" and rng.u() < 0.5:
                qty *= 2
            if sub in BULKY:
                qty = min(qty, BULKY_CAP[seg])
            qty = max(1, min(qty, q_cap))
            prob = (DISCOUNT_BASE[seg] * PROMO_MONTH.get(month, 1.0) * REGION_PROMO[region]
                    * SUBCATEGORY_PROMO.get(sub, 1.0) * YEAR_PROMO[year])
            discount = 0.0
            if rng.u() < min(prob, 0.9):
                if month == 1 and p["category"] == "Home & Living" and rng.u() < CLEARANCE_SHARE:
                    levels = CLEARANCE
                else:
                    levels = DISCOUNT_LEVELS[seg]
                discount = rng.choice([lv for lv, _w in levels], cumulative(w for _lv, w in levels))
            unit_price = money(p["list_price"] * PRICE_INDEX[year])
            unit_cost = money(unit_price * p["cost_ratio"] * rng.uniform(0.98, 1.02))
            sales = money(unit_price * qty * (1.0 - discount))
            profit = money(sales - money(unit_cost * qty))
            rows.append((f"ORD-{number:06d}", line_no, date.isoformat(), seg, region, state, p["category"], sub,
                         p["product_id"], p["product_name"], f"{unit_price:.2f}", qty, f"{discount:.2f}",
                         f"{sales:.2f}", f"{unit_cost:.2f}", f"{profit:.2f}"))
    stats = {"rows": len(rows), "orders": len(orders), "catalog_products": len(products),
             "products_sold": len({r[8] for r in rows})}
    return rows, stats


def to_csv_bytes(rows: list[tuple]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    w.writerow(COLUMNS)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _is_generated_dataset(path: Path) -> bool:
    try:
        with path.open("r", encoding="utf-8", newline="") as f:
            return tuple(next(csv.reader(f), ())) == COLUMNS
    except (OSError, UnicodeDecodeError):
        return False


def _is_generated_manifest(path: Path) -> bool:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("dataset_id") == DATASET_ID
    except (OSError, ValueError, AttributeError):
        return False


def _atomic_write(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate the synthetic retail demonstration dataset.")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    out: Path = a.output
    manifest: Path = a.manifest or out.with_name("synthetic_dataset_manifest.json")
    if out.suffix.lower() != ".csv" or manifest.suffix.lower() != ".json":
        ap.error("--output must be a .csv file and --manifest a .json file")
    if out.is_symlink() or manifest.is_symlink():
        ap.error("refusing to write through a symbolic link")
    if not out.parent.is_dir():
        ap.error("the output directory does not exist")
    for target, check in ((out, _is_generated_dataset), (manifest, _is_generated_manifest)):
        if target.exists():
            if not a.overwrite:
                ap.error(f"{target.name} already exists; pass --overwrite to replace a generated file")
            if not target.is_file() or not check(target):
                ap.error(f"{target.name} exists but is not a generated file of this project; not replaced")

    rows, stats = generate(a.seed)
    data = to_csv_bytes(rows)
    dates = sorted({r[2] for r in rows})
    source = Path(__file__).read_bytes()
    meta = {
        "dataset_id": DATASET_ID,
        "synthetic": True,
        "provenance": "Fully synthetic. Generated by scripts/generate_synthetic_data.py from documented "
                      "assumptions; not derived from, sampled from or calibrated to any real transactions.",
        "notice": "Synthetic demonstration data - not real transactions.",
        "schema_version": SCHEMA_VERSION,
        "generator": {"path": "scripts/generate_synthetic_data.py", "version": GENERATOR_VERSION,
                      "sha256": hashlib.sha256(source).hexdigest()},
        "seed": a.seed,
        "default_seed": DEFAULT_SEED,
        "settings": {"years": [START_YEAR, END_YEAR], "base_orders_per_month": BASE_ORDERS_PER_MONTH,
                     "seasonality": list(SEASON), "year_demand": {str(k): v for k, v in YEAR_DEMAND.items()},
                     "price_index": {str(k): v for k, v in PRICE_INDEX.items()}, "segments": SEGMENTS,
                     "max_lines_per_order": MAX_LINES},
        "file": {"name": out.name, "encoding": "utf-8", "line_terminator": "LF", "header": True,
                 "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)},
        "columns": list(COLUMNS),
        "row_count": stats["rows"], "column_count": len(COLUMNS), "order_count": stats["orders"],
        "product_count": stats["products_sold"], "catalog_product_count": stats["catalog_products"],
        "date_range": {"first_order_date": dates[0], "last_order_date": dates[-1],
                       "calendar_coverage": [f"{START_YEAR}-01-01", f"{END_YEAR}-12-31"]},
        "generation_environment": {"python": platform.python_version(),
                                   "implementation": platform.python_implementation(),
                                   "os": platform.system(), "machine": platform.machine()},
        "financial_model": ASSUMPTIONS,
        "intended_use": "Demonstration of the Retail Sales Analytics dashboard and its tests.",
        "limitations": ["Patterns (seasonality, discounting, margins) are designed assumptions, not empirical "
                        "findings about any real business.",
                        "No customer-level data is generated.",
                        "Byte-identical output is guaranteed only for the tested Python/platform combinations."],
    }
    _atomic_write(out, data)
    _atomic_write(manifest, (json.dumps(meta, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({"output": out.name, "manifest": manifest.name, "sha256": meta["file"]["sha256"],
                      "rows": stats["rows"], "orders": stats["orders"], "products": stats["products_sold"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
