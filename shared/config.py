"""Shared IDs, time rules and reference data for all generators (merged schema)."""
import os
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

SEED = 20261130
SEED_OFFSETS = {
    "users": 1, "catalog": 2, "carts": 3, "orders": 4,
    "returns": 5, "events": 6, "sessions": 7,
}

REPORT_TZ = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")

# Both generators must use the same date: export ECOM_AS_OF=2026-12-05
_as_of_env = os.environ.get("ECOM_AS_OF")
AS_OF_DATE: date = (date.fromisoformat(_as_of_env) if _as_of_env
                    else datetime.now(REPORT_TZ).date())

HISTORY_DAYS = 365
# "Past six months" (task 2): Redis keeps recently viewed products for the same window,
# so the Redis answer and the MongoDB event-log answer always cover the same period.
SIX_MONTHS = timedelta(days=183)


def local_dt(days_ago: int, hhmm: str = "12:00") -> datetime:
    """Chicago time `days_ago` days before AS_OF, returned in UTC."""
    h, m = map(int, hhmm.split(":"))
    d = AS_OF_DATE - timedelta(days=days_ago)
    return datetime(d.year, d.month, d.day, h, m, tzinfo=REPORT_TZ).astimezone(UTC)


def as_of_now() -> datetime:
    """'Now' for queries: start of AS_OF day (Chicago), in UTC."""
    return local_dt(0, "00:00")


SARAH_USER_ID = 1
USER_ID_MIN, USER_ID_MAX = 1, 10_000

# return_policy_id: (name, return_window_days, restocking_fee_pct, exchange_allowed)
RETURN_POLICIES = {
    1: ("Standard", 30, 0.00, True),
    2: ("Electronics", 30, 15.00, True),
    3: ("Kitchen", 30, 10.00, True),
}

# Top-level categories own a product_id block.
# category_id: (name, slug, first_product_id, last_product_id, return_policy_id)
CATEGORIES = {
    1: ("Headphones",                "headphones",  1,    500,  2),
    2: ("Fashion",                   "fashion",     501,  2500, 1),
    3: ("Home Décor",                "home-decor",  2501, 3500, 1),
    4: ("Smartphones & Accessories", "smartphones", 3501, 4000, 2),
    5: ("Kitchen",                   "kitchen",     4001, 4500, 3),
    6: ("Books",                     "books",       4501, 5000, 1),
}

# Leaf categories (products.category_id points here). category_id: (name, slug, parent_id)
LEAF_CATEGORIES = {
    11: ("Over-Ear Headphones", "over-ear", 1),
    12: ("On-Ear Headphones", "on-ear", 1),
    13: ("Earbuds", "earbuds", 1),
    21: ("Dresses", "dresses", 2),
    22: ("Tops", "tops", 2),
    23: ("Bottoms", "bottoms", 2),
    24: ("Outerwear", "outerwear", 2),
    25: ("Bags & Accessories", "fashion-accessories", 2),
    31: ("Vases", "vases", 3),
    32: ("Textiles", "textiles", 3),
    33: ("Candles", "candles", 3),
    34: ("Lighting", "lighting", 3),
    35: ("Wall Décor", "wall-decor", 3),
    36: ("Planters & Baskets", "planters-baskets", 3),
    41: ("Phone Cases", "phone-cases", 4),
    42: ("Chargers & Power", "chargers-power", 4),
    43: ("Phone Accessories", "phone-accessories", 4),
    51: ("Drinkware", "drinkware", 5),
    52: ("Cookware", "cookware", 5),
    53: ("Kitchen Tools", "kitchen-tools", 5),
    61: ("Fiction", "fiction", 6),
    62: ("Non-Fiction", "non-fiction", 6),
}

PRODUCT_ID_MIN, PRODUCT_ID_MAX = 1, 5_000


def category_of(product_id: int) -> int:
    """Top-level category of a product, from its ID block."""
    for cid, (_, _, lo, hi, _) in CATEGORIES.items():
        if lo <= product_id <= hi:
            return cid
    raise ValueError(f"product_id {product_id} outside all category blocks")


def category_path(leaf_id: int) -> list:
    """Slugs from top level to leaf, e.g. ['fashion', 'dresses']."""
    name, slug, parent = LEAF_CATEGORIES[leaf_id]
    return [CATEGORIES[parent][1], slug]


# variant_id = product_id * 100 + k (k = 1..99); fashion: color-major, size-minor
SIZE_ORDER = ["XS", "S", "M", "L", "XL", "XXL"]


def variant_id(product_id: int, k: int) -> int:
    assert 1 <= k <= 99
    return product_id * 100 + k


def product_of_variant(vid: int) -> int:
    return vid // 100


# IDs 1..1000 in MySQL tables are reserved for Sarah; random data starts at 1001
FIXTURE_RESERVED_MAX = 1_000
RANDOM_ID_START = 1_001
RANDOM_ORDER_COUNT = 100_000

# shipping_option_id: (code, name, carrier, min_days, max_days, base_fee, is_return_option)
SHIPPING_OPTIONS = {
    1: ("STANDARD", "Standard", "USPS", 5, 7, 5.99, False),
    2: ("TWO_DAY", "Two-Day", "UPS", 2, 3, 12.99, False),
    3: ("OVERNIGHT", "Overnight", "FedEx", 1, 1, 24.99, False),
    4: ("RETURN_LABEL", "Return - Prepaid Label", "USPS", 5, 7, 0.00, True),
}
TAX_RATES = {          # applied to subtotal only
    "IL": 0.0625, "TX": 0.0625, "CA": 0.0725, "NY": 0.0400,
    "WA": 0.0650, "FL": 0.0600, "MA": 0.0625, "GA": 0.0400,
}

# Orders that count as a purchase (Q10, Q13, Neo4j)
PURCHASE_STATUSES = ("paid", "shipped", "delivered", "partially_returned", "returned")


def event_id(n: int) -> str:
    return f"evt_{n:010d}"


DEVICES = ["laptop", "tablet", "mobile", "desktop"]
