# Synthetic Dataset

The dashboard runs on one synthetic demonstration dataset:

| File | Purpose |
|---|---|
| `data/demo/synthetic_retail_sales.csv` | Order lines (UTF-8, LF line endings, header row) |
| `data/demo/synthetic_dataset_manifest.json` | Dataset identity, generator version and checksum, seed, settings, counts, assumptions |

The data was created by `scripts/generate_synthetic_data.py`. Every product, price, cost ratio, probability and
seasonal factor is an explicit assumption in that script. No external data is read, sampled or used to fit any
parameter, and the generator makes no network access.

## Facts

| Property | Value |
|---|---|
| Order lines | 12,698 |
| Orders | 5,600 (1–9 lines each) |
| Products | 234 (78 base products × 3 tiers) |
| Order dates | 2021-01-01 to 2024-12-31 (48 complete months) |
| Geography | 50 states and the District of Columbia, 4 U.S. Census Bureau regions |
| Currency | USD |
| Seed | 20240101 |
| SHA-256 (CSV) | `1b350f93acefb61098f4562f4fa235c0997bf2a7a4f23d65938f2656cea12fc2` |

## Data contract

Columns, in this order:

| Column | Type | Rules |
|---|---|---|
| `order_id` | text | `ORD-` followed by 6 digits |
| `order_line` | integer | 1, 2, … within the order |
| `order_date` | date | ISO `YYYY-MM-DD`; identical for all lines of an order |
| `segment` | text | Individual, Small Business, Enterprise; identical for all lines of an order |
| `region` | text | Northeast, Midwest, South, West; must match the state |
| `state` | text | U.S. state or District of Columbia; identical for all lines of an order |
| `category` | text | one of 4 categories; must match the subcategory |
| `subcategory` | text | one of 14 subcategories |
| `product_id` | text | two letters, three letters and three digits, e.g. `EC-CMP-101`; one name, category and subcategory per ID |
| `product_name` | text | fictional generic product name with tier |
| `unit_price` | decimal | list price × tier factor × annual price index, > 0 |
| `quantity` | integer | ≥ 1 |
| `discount` | decimal | 0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40 or 0.50 |
| `sales` | decimal | unit_price × quantity × (1 − discount), rounded to cents (validated within 0.005) |
| `unit_cost` | decimal | > 0 |
| `profit` | decimal | sales − unit_cost × quantity, rounded to cents (validated within 0.01); may be negative |

`(order_id, order_line)` is unique. The dataset contains no customer identifiers, names, addresses or postal codes.

## Generation design

- **Catalog:** 4 categories, 14 subcategories, 78 generic base products (for example "Laptop 14-inch",
  "Standing Desk", "Gel Pens 12-Pack") in three tiers: Essential (list price × 1.0), Plus (× 1.3) and Pro (× 1.7).
  Each subcategory has an assumed cost ratio (unit cost as a share of the price); low-margin subcategories such as
  Computers are more sensitive to discounts.
- **Customer segments:** Individual (56 % of orders), Small Business (30 %) and Enterprise (14 %). Segments differ
  in category mix, number of lines per order, quantities and the probability and depth of discounts.
- **Geography:** each order is assigned a state with probability proportional to an approximate population weight;
  regions follow the U.S. Census Bureau classification.
- **Demand over time:** about 105 base orders per month, multiplied by a monthly seasonality profile (strongest in
  November and December), a year factor (2022 growth, a softer 2023, a stronger 2024) and random noise. List prices
  rise with an annual price index.
- **Discounts:** the probability of a discount depends on the segment, month (promotional months), region,
  subcategory and year; January includes clearance discounts on home goods. Discounts deeper than a product's gross
  margin produce loss-making lines.
- **Costs and profit:** unit cost = unit price × subcategory cost ratio × a product factor and a small line-level
  variation; profit = sales − unit cost × quantity.

The exact parameters are listed at the top of the generator script and are recorded in the manifest.

## Determinism and reproduction

All randomness comes from one `random.Random(seed)` instance, using only its `random()` method in a fixed order.

```bash
python scripts/generate_synthetic_data.py --output data/demo/synthetic_retail_sales.csv --overwrite
```

With the default seed this reproduces the shipped CSV byte for byte on the tested combinations (CPython 3.12.16 on
macOS arm64 and on Linux arm64). The manifest also records the generating environment and the output file name, so
the manifest itself differs between platforms while the recorded data checksum stays the same. Other seeds produce
different datasets with the same structure. The generator refuses to overwrite files it did not create, refuses
symbolic links and writes files atomically.

## Integrity checks in the application

Before showing any result, the application:

1. reads the dataset only from `data/demo/` inside the project folder (no environment variable, link parameter or
   upload can select another file; symbolic links and files outside the folder are refused);
2. checks the file size and its SHA-256 checksum against the approved value in `retail_analytics/config.py` and
   against the manifest;
3. parses exactly the verified bytes and validates the data contract above.

If any check fails, the application shows a short message and no data. Using a different dataset therefore requires
a deliberate code change (a new approved checksum), not a configuration change.

## Limitations

The data illustrates the dashboard; its patterns are designed assumptions and not findings about any real retailer.
