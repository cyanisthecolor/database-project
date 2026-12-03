"""Step 3: behavior events -> MongoDB (events);
view counters and recently viewed -> Redis (product:views, user:{user_id}:recent).

Needs the catalog (step 1) in MySQL. Run from the repo root:  python -m generator.events
Cart events (add_to_cart, remove_from_cart, checkout_start) come next, from the MySQL carts:
python -m generator.cart_events.
"""
import math
import random
import uuid
from collections import Counter, defaultdict
from datetime import timedelta
from itertools import accumulate

from shared.config import (CATEGORIES, DEVICES, HISTORY_DAYS, SARAH_USER_ID, SEED, SEED_OFFSETS,
                           SIX_MONTHS, USER_ID_MAX, as_of_now, category_of, event_id, local_dt, product_of_variant)
from shared.sarah_fixture import CARTS, SEARCHES, VIEWS
from generator.db import mongo_db, mysql_conn, redis_client

TARGET_EVENTS = 560_000
RANDOM_FIRST_ID = 1001
BEHAVIOR_TYPES = ["view", "click", "search"]
RECENT_SIZE = 20
RECENT_TTL = SIX_MONTHS            # same window as task 2

SEARCH_TERMS = {
    1: ["headphones", "wireless headphones", "noise cancelling headphones", "earbuds",
        "bluetooth earbuds", "over ear headphones", "gaming headset", "wired earphones"],
    2: ["summer dress", "linen dress", "jeans", "denim jacket", "t-shirt", "cotton t-shirt",
        "sweater", "blazer", "midi skirt", "hoodie"],
    3: ["ceramic vase", "throw pillow", "scented candle", "table lamp", "wall mirror",
        "area rug", "planter", "picture frame"],
    4: ["phone case", "iphone case", "usb c charger", "power bank", "screen protector",
        "charging cable"],
    5: ["mug set", "chef knife", "french press", "cast iron skillet", "cutting board", "dutch oven"],
    6: ["mystery novel", "cookbook", "travel book", "biography", "new fiction"],
}
# Chicago hour-of-day activity, 0..23
HOUR_WEIGHTS = [1.0, 0.6, 0.4, 0.3, 0.3, 0.5, 1.2, 2.0, 2.5, 2.6, 2.6, 2.8,
                3.0, 2.8, 2.6, 2.6, 2.8, 3.2, 3.8, 4.2, 4.4, 4.0, 3.0, 1.8]
DEVICE_WEIGHTS = [0.30, 0.15, 0.40, 0.15]


def dwell(rng):
    return int(min(max(rng.lognormvariate(math.log(40_000), 0.9), 2_000), 900_000))


class Generator:
    def __init__(self, products):
        self.rng = random.Random(SEED + SEED_OFFSETS["events"])
        self.by_cat = defaultdict(list)
        for pid, in products:
            self.by_cat[category_of(pid)].append(pid)
        self.cat_ids = sorted(self.by_cat)
        self.cum = {}
        for cid, pids in self.by_cat.items():
            self.rng.shuffle(pids)
            total, cw = 0.0, []
            for rank in range(len(pids)):
                total += 1 / (rank + 1) ** 1.05
                cw.append(total)
            self.cum[cid] = cw

        self.users = list(range(SARAH_USER_ID + 1, USER_ID_MAX + 1))
        self.user_cum = list(accumulate(self.rng.lognormvariate(0, 1) for _ in self.users))
        self.user_pref = {u: [self.rng.random() ** 2 for _ in self.cat_ids] for u in self.users}
        self.days = list(range(1, HISTORY_DAYS + 1))
        self.day_cum = list(accumulate(0.7 + 0.6 * (1 - d / HISTORY_DAYS) for d in self.days))
        self.hour_cum = list(accumulate(HOUR_WEIGHTS))
        self.device_cum = list(accumulate(DEVICE_WEIGHTS))

    def uid(self):
        return str(uuid.UUID(int=self.rng.getrandbits(128), version=4))

    def product(self, cid):
        return self.rng.choices(self.by_cat[cid], cum_weights=self.cum[cid])[0]

    def vary(self, term):
        r = self.rng.random()
        if r < 0.15:
            return term.title()
        if r < 0.20:
            return term + " "
        return term

    def session(self):
        rng = self.rng
        user = rng.choices(self.users, cum_weights=self.user_cum)[0]
        cat = rng.choices(self.cat_ids, weights=self.user_pref[user])[0]
        device = rng.choices(DEVICES, cum_weights=self.device_cum)[0]
        day = rng.choices(self.days, cum_weights=self.day_cum)[0]
        hour = rng.choices(range(24), cum_weights=self.hour_cum)[0]
        t = local_dt(day, f"{hour:02d}:{rng.randint(0, 59):02d}") + timedelta(seconds=rng.randint(0, 59))
        sid = self.uid()
        out = []

        def ev(kind, when, **fields):
            out.append({"ts": when, "user_id": user, "session_id": sid, "device": device,
                        "type": kind, **fields})

        if rng.random() < 0.45:
            ev("search", t, query=self.vary(rng.choice(SEARCH_TERMS[cat])), results_count=rng.randint(0, 300))
            source = "search"
        else:
            source = rng.choice(["category", "home", "recommendation"])

        for _ in range(1 + min(int(rng.expovariate(0.6)), 9)):
            t += timedelta(seconds=rng.randint(5, 90))
            view_cat = cat if rng.random() < 0.85 else rng.choice(self.cat_ids)
            pid = self.product(view_cat)
            slug = CATEGORIES[view_cat][1]
            if rng.random() < 0.7:
                ev("click", t, product_id=pid, category=slug, source=source, position=rng.randint(1, 24))
                t += timedelta(seconds=rng.randint(1, 3))
            view = {"product_id": pid, "category": slug, "source": source}
            if rng.random() < 0.9:
                view["dwell_ms"] = dwell(rng)
            ev("view", t, **view)
            t += timedelta(milliseconds=view.get("dwell_ms", 30_000))
            source = rng.choice(["recommendation", "category", "search"])
        return out

    def random_events(self, target):
        events = []
        while len(events) < target:
            events.extend(self.session())
        return events


def sarah_events():
    rng = random.Random(SEED + SEED_OFFSETS["events"] + 1000)
    ns = uuid.NAMESPACE_URL
    out = []

    def base(kind, days_ago, hhmm, device):
        return {"ts": local_dt(days_ago, hhmm), "user_id": SARAH_USER_ID,
                "session_id": str(uuid.uuid5(ns, f"sarah/{device}/{days_ago}")),
                "device": device, "type": kind}

    for d, hhmm, device, pid in VIEWS:
        out.append(base("view", d, hhmm, device) | {
            "product_id": pid, "category": CATEGORIES[category_of(pid)][1], "dwell_ms": rng.randint(20_000, 240_000)})

    for d, hhmm, device, q in SEARCHES:
        out.append(base("search", d, hhmm, device) | {"query": q, "results_count": rng.randint(5, 120)})

    for cart in CARTS:
        for d, hhmm, device, action, vid, qty in cart.get("events", []):
            out.append(base(action, d, hhmm, device) | {
                "product_id": product_of_variant(vid), "variant_id": vid, "quantity": qty,
                "cart_id": cart["cart_id"]})

    out.sort(key=lambda e: e["ts"])
    for i, e in enumerate(out, start=1):
        e["event_id"] = event_id(i)
    return out


def view_stats(events, now):
    counts = Counter()
    latest = defaultdict(dict)
    for e in events:
        if e["type"] == "view":
            counts[e["product_id"]] += 1
            seen = latest[e["user_id"]]
            if e["ts"] > seen.get(e["product_id"], e["ts"] - timedelta(1)):
                seen[e["product_id"]] = e["ts"]
    recent = {}
    for user, seen in latest.items():
        top = sorted(seen.items(), key=lambda kv: kv[1], reverse=True)[:RECENT_SIZE]
        age = now - top[0][1]
        if age < RECENT_TTL:
            recent[user] = (top, int((RECENT_TTL - age).total_seconds()))
    return counts, recent


def load_products():
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT product_id FROM products WHERE status = 'active' ORDER BY product_id")
            return cur.fetchall()
    finally:
        conn.close()


def write_mongo(events, db=None):
    db = db if db is not None else mongo_db()
    db.events.delete_many({"$or": [{"type": {"$in": BEHAVIOR_TYPES}}, {"user_id": SARAH_USER_ID}]})
    for i in range(0, len(events), 10_000):
        db.events.insert_many(events[i:i + 10_000], ordered=False)


def write_redis(counts, recent, r=None):
    r = r if r is not None else redis_client()
    r.delete("product:views")
    for key in r.scan_iter("user:*:recent", count=1000):
        r.delete(key)
    items = list(counts.items())
    for i in range(0, len(items), 5000):
        r.zadd("product:views", {str(pid): n for pid, n in items[i:i + 5000]})
    pipe = r.pipeline(transaction=False)
    for n, (user, (top, ttl)) in enumerate(recent.items(), start=1):
        key = f"user:{user}:recent"
        pipe.zadd(key, {str(pid): int(ts.timestamp() * 1000) for pid, ts in top})
        pipe.expire(key, ttl)
        if n % 1000 == 0:
            pipe.execute()
    pipe.execute()


def build_events():
    gen = Generator(load_products())
    sarah = sarah_events()
    rand = gen.random_events(TARGET_EVENTS - len(sarah))
    for i, e in enumerate(rand, start=RANDOM_FIRST_ID):
        e["event_id"] = event_id(i)
    return sarah + rand


def main():
    events = build_events()
    write_mongo(events)
    counts, recent = view_stats(events, as_of_now())
    write_redis(counts, recent)
    by_type = Counter(e["type"] for e in events)
    print(f"events: {len(events)}  " + ", ".join(f"{k}={v}" for k, v in sorted(by_type.items())))
    print(f"Sarah's events: {sum(1 for e in events if e['user_id'] == SARAH_USER_ID)}")
    print(f"Redis: product:views with {len(counts)} products, {len(recent)} user:{{id}}:recent keys")


if __name__ == "__main__":
    main()
