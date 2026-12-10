"""Fixed domains of the synthetic dataset: product taxonomy, customer segments and U.S. geography.

The product taxonomy and segments are original to this project. Regions follow the U.S. Census Bureau's
four-region classification; states are the 50 states plus the District of Columbia with USPS codes.
"""

from __future__ import annotations

CATEGORIES: dict[str, tuple[str, ...]] = {
    "Electronics": ("Computers", "Computer Accessories", "Audio", "Smart Devices"),
    "Home & Living": ("Home Furniture", "Lighting", "Kitchenware", "Home Storage"),
    "Office & Stationery": ("Paper Products", "Writing Tools", "Office Equipment"),
    "Lifestyle": ("Sports", "Travel Accessories", "Personal Accessories"),
}
SUBCATEGORY_TO_CATEGORY: dict[str, str] = {s: c for c, subs in CATEGORIES.items() for s in subs}

SEGMENTS: tuple[str, ...] = ("Individual", "Small Business", "Enterprise")

REGIONS: dict[str, tuple[str, ...]] = {
    "Northeast": ("Connecticut", "Maine", "Massachusetts", "New Hampshire", "New Jersey", "New York",
                  "Pennsylvania", "Rhode Island", "Vermont"),
    "Midwest": ("Illinois", "Indiana", "Iowa", "Kansas", "Michigan", "Minnesota", "Missouri", "Nebraska",
                "North Dakota", "Ohio", "South Dakota", "Wisconsin"),
    "South": ("Alabama", "Arkansas", "Delaware", "District of Columbia", "Florida", "Georgia", "Kentucky",
              "Louisiana", "Maryland", "Mississippi", "North Carolina", "Oklahoma", "South Carolina",
              "Tennessee", "Texas", "Virginia", "West Virginia"),
    "West": ("Alaska", "Arizona", "California", "Colorado", "Hawaii", "Idaho", "Montana", "Nevada",
             "New Mexico", "Oregon", "Utah", "Washington", "Wyoming"),
}
STATE_TO_REGION: dict[str, str] = {s: r for r, states in REGIONS.items() for s in states}

STATE_CODES: dict[str, str] = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
    "Connecticut": "CT", "Delaware": "DE", "District of Columbia": "DC", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA",
    "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM",
    "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD",
    "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
    "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
}

#: Discount bands: label, lower bound (exclusive, None = exactly 0), upper bound (inclusive).
DISCOUNT_BANDS: tuple[str, ...] = ("No discount", "Low (>0–10%)", "Medium (>10–25%)", "High (>25%)")
DISCOUNT_BAND_EDGES: tuple[float, ...] = (0.0, 0.10, 0.25)
