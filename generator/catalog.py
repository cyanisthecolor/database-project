"""Step 1: catalog -> MySQL (products, product_variants, inventory), MongoDB (products),
Redis (stock:{variant_id}). Runs reference.py first.

Run from the repo root:  python -m generator.catalog
"""
import random
from datetime import datetime, time, timedelta

from shared.config import (AS_OF_DATE, CATEGORIES, LEAF_CATEGORIES, PRODUCT_ID_MAX, PRODUCT_ID_MIN,
                           SEED, SEED_OFFSETS, SIZE_ORDER, UTC, category_of, category_path, variant_id)
from shared.sarah_fixture import FIXTURE_PRODUCTS
from generator import reference
from generator.db import mongo_db, mysql_conn, redis_client
from generator.reference import BRAND_IDS, BRANDS

rng = random.Random(SEED + SEED_OFFSETS["catalog"])

COLORS = [
    ("midnight black", "black"), ("jet black", "black"), ("white", "white"), ("ivory", "white"),
    ("charcoal", "grey"), ("silver", "grey"), ("navy", "blue"), ("sky blue", "blue"),
    ("aqua blue", "blue"), ("cobalt", "blue"), ("crimson", "red"), ("burgundy", "red"),
    ("olive", "green"), ("sage green", "green"), ("sand", "beige"), ("oat", "beige"),
    ("chocolate", "brown"), ("tan", "brown"), ("blush", "pink"), ("mustard", "yellow"),
    ("lavender", "purple"), ("coral", "orange"), ("terracotta", "orange"),
]

PRICE_RANGE = {
    "headphones": (19, 399), "fashion": (15, 180), "home-decor": (12, 250),
    "smartphones": (9, 349), "kitchen": (8, 200), "books": (8, 40),
}


def pick_colors(lo, hi):
    return rng.sample(COLORS, rng.randint(lo, hi))


def price(slug):
    lo, hi = PRICE_RANGE[slug]
    return round(rng.uniform(lo, hi)) - 0.01 if rng.random() < 0.7 else round(rng.uniform(lo, hi), 2)


def headphones():
    form = rng.choice(["over-ear", "on-ear", "in-ear", "true wireless"])
    wired = form == "in-ear" and rng.random() < 0.4
    brand = rng.choice(BRANDS["headphones"])
    label = {"over-ear": "Over-Ear Headphones", "on-ear": "On-Ear Headphones",
             "in-ear": "In-Ear Monitors" if wired else "Wireless Earbuds",
             "true wireless": "True Wireless Earbuds"}[form]
    name = f"{brand} {rng.choice(['Pro', 'Air', 'Studio', 'Flex', 'Max', 'Lite', 'Echo', 'Nova', 'Wave'])} {rng.randint(1, 9)} {label}"
    attrs = {
        "form_factor": form,
        "connectivity": ["3.5mm wired"] if wired else rng.sample(["Bluetooth 5.3", "Bluetooth 5.2", "USB-C", "3.5mm aux"], rng.randint(1, 2)),
        "weight_g": rng.randint(4, 12) if form == "true wireless" else rng.randint(18, 380),
        "noise_cancelling": (not wired) and rng.random() < 0.55,
        "driver_size_mm": rng.choice([6, 8, 10, 12, 30, 40, 45, 50]),
    }
    if not wired:
        attrs["battery_life_hours"] = rng.randint(5, 60)
    leaf = {"over-ear": 11, "on-ear": 12}.get(form, 13)
    return leaf, brand, name, attrs, [dict(color=c, color_family=f) for c, f in pick_colors(1, 3)]


FASHION_ITEMS = {"Midi Dress": 21, "Maxi Dress": 21, "Crew T-Shirt": 22, "Button-Down Shirt": 22,
                 "Knit Sweater": 22, "Hoodie": 22, "Straight Jeans": 23, "Chino Pants": 23,
                 "Pleated Skirt": 23, "Denim Jacket": 24, "Blazer": 24, "Tote Bag": 25, "Scarf": 25}
FASHION_MATERIALS = ["linen", "cotton", "organic cotton", "denim", "wool blend", "merino wool",
                     "polyester", "silk", "viscose"]


def fashion():
    brand = rng.choice(BRANDS["fashion"])
    material = rng.choice(FASHION_MATERIALS)
    item = rng.choice(list(FASHION_ITEMS))
    name = f"{rng.choice(['Relaxed', 'Classic', 'Everyday', 'Tailored', 'Summer', 'Weekend', 'Cropped', 'Oversized'])} {material.title()} {item}"
    attrs = {
        "material": f"{rng.choice([100, 100, 95, 80, 70])}% {material}",
        "fit": rng.choice(["slim", "regular", "relaxed", "oversized"]),
        "care_instructions": rng.sample(["Machine wash cold", "Hand wash", "Dry clean only",
                                         "Tumble dry low", "Line dry", "Do not bleach"], 2),
    }
    if FASHION_ITEMS[item] == 25:
        return 25, brand, name, attrs, [dict(color=c, color_family=f) for c, f in pick_colors(1, 4)]
    start = rng.randint(0, 2)
    sizes = SIZE_ORDER[start:start + rng.randint(3, 6 - start)]
    variants = [dict(color=c, color_family=f, size=s) for c, f in pick_colors(1, 4) for s in sizes]
    return FASHION_ITEMS[item], brand, name, attrs, variants


DECOR_ITEMS = [("Vase", "ceramic", 31), ("Throw Pillow", "linen", 32), ("Scented Candle", "soy wax", 33),
               ("Table Lamp", "brass", 34), ("Picture Frame", "oak", 35), ("Wall Mirror", "glass", 35),
               ("Woven Basket", "seagrass", 36), ("Area Rug", "wool", 32), ("Planter", "terracotta", 36)]


def home_decor():
    brand = rng.choice(BRANDS["home-decor"])
    item, material, leaf = rng.choice(DECOR_ITEMS)
    name = f"{rng.choice(['Ribbed', 'Minimal', 'Handmade', 'Speckled', 'Rustic', 'Glazed', 'Woven', 'Arched'])} {material.title()} {item}"
    h = rng.randint(8, 120)
    attrs = {
        "material": material,
        "dimensions": dict(height=h, width=rng.randint(8, 90), depth=rng.randint(5, 60), unit="cm"),
        "weight": dict(value=round(rng.uniform(0.2, 9.0), 1), unit="kg"),
        "care_instructions": rng.sample(["Wipe with a dry cloth", "Hand wash only",
                                         "Keep away from direct sunlight", "Spot clean"], 2),
        "visualization_model": f"models/{item.lower().replace(' ', '_')}_{h}.glb",
    }
    if material == "ceramic":
        attrs["ceramic_type"] = rng.choice(["stoneware", "porcelain", "earthenware"])
    return leaf, brand, name, attrs, [dict(color=c, color_family=f) for c, f in pick_colors(1, 3)]


PHONES = ["Pixel 9", "Pixel 8", "iPhone 16", "iPhone 15", "Galaxy S24", "Galaxy A55"]


def smartphones():
    brand = rng.choice(BRANDS["smartphones"])
    item = rng.choice(["Phone Case", "Screen Protector", "USB-C Charger", "Charging Cable",
                       "Power Bank", "MagSafe Wallet", "Car Mount"])
    name = f"{brand} {rng.choice(['Slim', 'Rugged', 'Fast', 'Clear', 'Pro', 'Compact'])} {item}"
    attrs = {"accessory_type": item.lower(), "compatible_with": rng.sample(PHONES, rng.randint(1, 3))}
    if item in ("USB-C Charger", "Power Bank"):
        attrs["output_watts"] = rng.choice([20, 30, 45, 65])
    if item == "Power Bank":
        attrs["capacity_mah"] = rng.choice([5000, 10000, 20000])
    leaf = 41 if item == "Phone Case" else 42 if item in ("USB-C Charger", "Charging Cable", "Power Bank") else 43
    return leaf, brand, name, attrs, [dict(color=c, color_family=f) for c, f in pick_colors(1, 3)]


KITCHEN_ITEMS = [("Mug Set", "stoneware", 51), ("Mixing Bowl Set", "stainless steel", 52),
                 ("Chef's Knife", "carbon steel", 53), ("French Press", "borosilicate glass", 51),
                 ("Cast Iron Skillet", "cast iron", 52), ("Cutting Board", "walnut", 53),
                 ("Storage Jars", "glass", 53), ("Dutch Oven", "enameled cast iron", 52)]


def kitchen():
    brand = rng.choice(BRANDS["kitchen"])
    item, material, leaf = rng.choice(KITCHEN_ITEMS)
    name = f"{rng.choice(['Everyday', 'Pro', 'Classic', 'Artisan', 'Compact'])} {item}"
    attrs = {"material": material, "dishwasher_safe": rng.random() < 0.6}
    if item in ("Mug Set", "French Press", "Storage Jars", "Dutch Oven"):
        attrs["capacity_ml"] = rng.choice([350, 500, 600, 1000, 3500, 5500])
    return leaf, brand, name, attrs, [dict(color=c, color_family=f) for c, f in pick_colors(1, 2)]


def books():
    brand = rng.choice(BRANDS["books"])
    fmt = rng.choice(["paperback", "hardcover"])
    title = f"The {rng.choice(['Quiet', 'Last', 'Hidden', 'Silver', 'Long', 'Winter', 'Lost', 'Small'])} " \
            f"{rng.choice(['Garden', 'Harbor', 'Orchard', 'Letter', 'River', 'House', 'Map', 'Season'])}"
    attrs = {
        "author": f"{rng.choice('ABCDEFGHJKLMNPRSTW')}. {rng.choice(['Rivera', 'Chen', 'Okafor', 'Novak', 'Patel', 'Larsen', 'Moreau', 'Kim'])}",
        "pages": rng.randint(120, 640),
        "format": fmt,
        "genre": rng.choice(["fiction", "mystery", "biography", "cooking", "travel", "science"]),
    }
    leaf = 61 if attrs["genre"] in ("fiction", "mystery") else 62
    return leaf, brand, f"{title} ({fmt.title()})", attrs, [{}]


BUILDERS = {"headphones": headphones, "fashion": fashion, "home-decor": home_decor,
            "smartphones": smartphones, "kitchen": kitchen, "books": books}


def low_or_normal_stock():
    return rng.randint(0, 4) if rng.random() < 0.06 else rng.randint(5, 150)


def build_catalog():
    """Returns (products, variants, inventory, docs). Stock values are quantity_available."""
    global rng
    rng = random.Random(SEED + SEED_OFFSETS["catalog"])
    as_of = datetime.combine(AS_OF_DATE, time(0, 0))
    products, variants, inventory, docs = [], [], [], []
    for pid in range(PRODUCT_ID_MIN, PRODUCT_ID_MAX + 1):
        slug = CATEGORIES[category_of(pid)][1]
        if pid in FIXTURE_PRODUCTS:
            fx = FIXTURE_PRODUCTS[pid]
            leaf, brand, name, attrs = fx["leaf"], fx["brand"], fx["name"], fx["attributes"]
            rows = [(k, opts, float(p), stock, 0) for k, (opts, p, stock) in sorted(fx["variants"].items())]
        else:
            leaf, brand, name, attrs, options = BUILDERS[slug]()
            base = price(slug)
            rows = []
            for k, opts in enumerate(options, start=1):
                available = low_or_normal_stock()
                reserved = rng.randint(1, 3) if rng.random() < 0.1 else 0
                rows.append((k, opts, base, available, reserved))
        base_price = rows[0][2]
        created_at = as_of - timedelta(days=rng.randint(30, 730))
        weight = attrs.get("weight_g")

        products.append((pid, leaf, BRAND_IDS[brand], name, base_price, "active", created_at))
        doc_variants = []
        for k, opts, p, available, reserved in rows:
            vid = variant_id(pid, k)
            sku = f"SKU-{vid}"
            size, color, family = opts.get("size"), opts.get("color"), opts.get("color_family")
            variants.append((vid, pid, sku, size, color, family, p, weight, True))
            inventory.append((vid, available + reserved, reserved, 5, as_of))
            doc_variants.append({"variant_id": vid, "sku": sku, "size": size, "color": color,
                                 "color_family": family, "price": p})
        docs.append({
            "_id": pid, "product_id": pid, "name": name,
            "category": {"id": leaf, "slug": LEAF_CATEGORIES[leaf][1], "path": category_path(leaf)},
            "brand": {"id": BRAND_IDS[brand], "name": brand},
            "base_price": base_price, "attributes": attrs, "variants": doc_variants,
            "created_at": created_at.replace(tzinfo=UTC),
        })
    return products, variants, inventory, docs


def load_mysql(products, variants, inventory):
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            reference.upsert(cur, "products", ["product_id", "category_id", "brand_id", "name", "base_price",
                                               "status", "created_at"], products)
            for i in range(0, len(variants), 5000):
                reference.upsert(cur, "product_variants", ["variant_id", "product_id", "sku", "size", "color",
                                                           "color_family", "price", "weight_g", "is_active"],
                                 variants[i:i + 5000])
                reference.upsert(cur, "inventory", ["variant_id", "quantity_on_hand", "quantity_reserved",
                                                    "reorder_point", "updated_at"], inventory[i:i + 5000])
        conn.commit()
    finally:
        conn.close()


def load_mongo(docs, db=None):
    db = db if db is not None else mongo_db()
    db.products.delete_many({})
    for i in range(0, len(docs), 1000):
        db.products.insert_many(docs[i:i + 1000], ordered=False)


def load_redis(inventory, r=None):
    r = r if r is not None else redis_client()
    pipe = r.pipeline(transaction=False)
    for n, (vid, on_hand, reserved, _, _) in enumerate(inventory, start=1):
        pipe.set(f"stock:{vid}", on_hand - reserved)
        if n % 5000 == 0:
            pipe.execute()
    pipe.execute()


def main():
    reference.main()
    products, variants, inventory, docs = build_catalog()
    load_mysql(products, variants, inventory)
    load_mongo(docs)
    load_redis(inventory)
    low = sum(1 for v in inventory if v[1] - v[2] < 5)
    print(f"products: {len(products)}, variants: {len(variants)} ({low} with quantity_available < 5)")


if __name__ == "__main__":
    main()
