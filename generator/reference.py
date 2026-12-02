"""Step 0: reference data -> MySQL (return_policies, categories, brands, tax_rates, shipping_options).

Run from the repo root:  python -m generator.reference   (catalog.py also runs it first)
"""
from shared.config import CATEGORIES, LEAF_CATEGORIES, RETURN_POLICIES, SHIPPING_OPTIONS, TAX_RATES
from generator.db import mysql_conn

BRANDS = {
    "headphones": ["AeroSound", "Pulse", "Sonora", "Vireo", "Kestrel Audio", "Halcyon", "BassLine"],
    "fashion": ["Coastline", "Basics Co", "Juniper & Ash", "Northfold", "Marlow", "Odessa"],
    "home-decor": ["Hearth & Kiln", "Lumen House", "Fernway", "Stone & Loom", "Nook"],
    "smartphones": ["Shieldly", "VoltEdge", "Nexa", "Orbit Mobile", "CordCraft"],
    "kitchen": ["Brewline", "Copperleaf", "Forge & Fold", "Pantry Lab"],
    "books": ["Willow Press", "Harbor Books", "Lantern House", "North Star Publishing"],
}
BRAND_IDS = {name: i for i, name in enumerate(
    (b for slug in BRANDS for b in BRANDS[slug]), start=1)}


def upsert(cur, table, cols, rows):
    sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
           f"ON DUPLICATE KEY UPDATE " + ", ".join(f"{c}=VALUES({c})" for c in cols[1:]))
    cur.executemany(sql, rows)


def main():
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            upsert(cur, "return_policies",
                   ["return_policy_id", "name", "return_window_days", "restocking_fee_pct", "exchange_allowed"],
                   [(pid, *v) for pid, v in RETURN_POLICIES.items()])
            upsert(cur, "categories", ["category_id", "parent_id", "name", "slug", "return_policy_id"],
                   [(cid, None, name, slug, policy) for cid, (name, slug, _, _, policy) in CATEGORIES.items()])
            upsert(cur, "categories", ["category_id", "parent_id", "name", "slug", "return_policy_id"],
                   [(cid, parent, name, slug, CATEGORIES[parent][4])
                    for cid, (name, slug, parent) in LEAF_CATEGORIES.items()])
            upsert(cur, "brands", ["brand_id", "name"], [(i, n) for n, i in BRAND_IDS.items()])
            upsert(cur, "tax_rates", ["state", "tax_rate"], list(TAX_RATES.items()))
            upsert(cur, "shipping_options",
                   ["shipping_option_id", "code", "name", "carrier", "min_days", "max_days", "base_fee", "is_return_option"],
                   [(sid, *v) for sid, v in SHIPPING_OPTIONS.items()])
        conn.commit()
    finally:
        conn.close()
    print(f"reference data: {len(RETURN_POLICIES)} return policies, "
          f"{len(CATEGORIES) + len(LEAF_CATEGORIES)} categories, {len(BRAND_IDS)} brands, "
          f"{len(TAX_RATES)} tax rates, {len(SHIPPING_OPTIONS)} shipping options")


if __name__ == "__main__":
    main()
