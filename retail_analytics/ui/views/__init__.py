"""Dashboard views. ``REGISTRY`` maps the stable URL view id to (title, render function)."""

from __future__ import annotations

from . import category_product, discounts, geography_customer, methodology, overview, sales_trends

REGISTRY = {
    "overview": (overview.TITLE, overview.render),
    "sales-trends": (sales_trends.TITLE, sales_trends.render),
    "category-product": (category_product.TITLE, category_product.render),
    "geography-customer": (geography_customer.TITLE, geography_customer.render),
    "discounts": (discounts.TITLE, discounts.render),
    "methodology": (methodology.TITLE, methodology.render),
}
