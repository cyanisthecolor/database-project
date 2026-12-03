"""Step 4: cart actions -> MongoDB (events), derived from the carts in MySQL.

Needs steps 2 (commerce) and 3 (events). Run from the repo root:  python -m generator.cart_events

Every cart item in MySQL gets an add_to_cart event at cart_items.added_at, so the behaviour log
and the system of record agree. Some carts also get a variant that was added and then removed
(another size or colour of a product already in the cart), and every converted cart gets a
checkout_start event shortly before its order. Sarah's carts 6 and 8 already have hand-written
events in shared/sarah_fixture.py and are skipped here.
"""
import random
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from shared.config import SEED, SEED_OFFSETS, UTC, as_of_now, category_of, CATEGORIES, event_id, product_of_variant
from shared.sarah_fixture import CARTS as SARAH_CARTS
from generator.db import mongo_db, mysql_conn

CART_TYPES = ["add_to_cart", "remove_from_cart", "checkout_start"]
FIRST_ID = 100_000_001          # event_id range for cart events; behaviour events stay below 1,000,000
REMOVE_SHARE = 0.12             # carts where one variant was added and later removed
FIXTURE_CARTS = sorted(c["cart_id"] for c in SARAH_CARTS if c.get("events"))
NS = uuid.NAMESPACE_URL


def utc(epoch):
    return datetime.fromtimestamp(int(epoch), UTC)


def load_carts():
    """cart rows and their items (in added order), plus the variants of every product."""
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SET time_zone = '+00:00'")
            cur.execute("""SELECT c.cart_id, c.user_id, c.status, c.created_device, c.last_device,
                                  UNIX_TIMESTAMP(c.created_at), UNIX_TIMESTAMP(c.updated_at),
                                  UNIX_TIMESTAMP(o.placed_at)
                           FROM carts c LEFT JOIN orders o ON o.cart_id = c.cart_id
                           ORDER BY c.cart_id""")
            carts = cur.fetchall()
            cur.execute("""SELECT cart_id, variant_id, quantity, UNIX_TIMESTAMP(added_at)
                           FROM cart_items ORDER BY cart_id, added_at, variant_id""")
            items = defaultdict(list)
            for cid, vid, qty, at in cur.fetchall():
                items[cid].append((vid, qty, utc(at)))
            cur.execute("SELECT product_id, variant_id FROM product_variants")
            siblings = defaultdict(list)
            for pid, vid in cur.fetchall():
                siblings[pid].append(vid)
        return carts, items, siblings
    finally:
        conn.close()


def build_cart_events(carts, items, siblings, now=None):
    now = now or as_of_now()
    latest = now - timedelta(seconds=1)       # every event is strictly before "now"
    rng = random.Random(SEED + SEED_OFFSETS["carts"] + 200)
    skip = set(FIXTURE_CARTS)
    out = []
    for cid, uid, status, cdev, ldev, created, updated, placed in carts:
        if cid in skip or not items[cid]:
            continue
        lines = items[cid]

        def device(i, n=len(lines)):
            if cdev == ldev or i == 0:
                return cdev
            return ldev if i == n - 1 else rng.choice([cdev, ldev])

        def ev(kind, ts, dev, **fields):
            out.append({"ts": min(ts, latest), "user_id": uid,
                        "session_id": str(uuid.uuid5(NS, f"cart/{cid}/{dev}")), "device": dev,
                        "type": kind, "cart_id": cid, **fields})

        def item(vid, qty):
            pid = product_of_variant(vid)
            return {"product_id": pid, "variant_id": vid, "quantity": qty,
                    "category": CATEGORIES[category_of(pid)][1]}

        for i, (vid, qty, at) in enumerate(lines):
            ev("add_to_cart", at, device(i), **item(vid, qty))

        # tried another size/colour first, then removed it
        first_vid, _, first_at = lines[0]
        others = [v for v in siblings[product_of_variant(first_vid)] if v not in {l[0] for l in lines}]
        if others and rng.random() < REMOVE_SHARE:
            end = lines[1][2] if len(lines) > 1 else utc(updated)
            gap = (end - first_at).total_seconds()
            if gap > 60:
                added = first_at + timedelta(seconds=rng.uniform(1, gap / 2))
                removed = added + timedelta(seconds=rng.uniform(20, gap / 2))
                wrong = rng.choice(others)
                ev("add_to_cart", added, cdev, **item(wrong, 1))
                ev("remove_from_cart", removed, cdev, **item(wrong, 1))

        if status == "converted" and placed is not None:
            at = utc(placed) - timedelta(seconds=rng.randint(20, 100))
            ev("checkout_start", at, ldev, item_count=len(lines))

    out.sort(key=lambda e: (e["ts"], e["cart_id"]))
    for n, e in enumerate(out, start=FIRST_ID):
        e["event_id"] = event_id(n)
    return out


def write_mongo(events, db=None):
    db = db if db is not None else mongo_db()
    db.events.delete_many({"type": {"$in": CART_TYPES}, "cart_id": {"$nin": FIXTURE_CARTS}})
    for i in range(0, len(events), 10_000):
        db.events.insert_many(events[i:i + 10_000], ordered=False)


def main():
    events = build_cart_events(*load_carts())
    write_mongo(events)
    by_type = Counter(e["type"] for e in events)
    print(f"cart events: {len(events)}  " + ", ".join(f"{k}={v}" for k, v in sorted(by_type.items())))


if __name__ == "__main__":
    main()
