"""Step 2: users, addresses, payment methods, carts, orders, payments, shipments, returns
-> MySQL (system of record); active carts -> Redis.

Needs the catalog (step 1) in MySQL. Run from the repo root:  python -m generator.commerce

Sarah's rows come from shared/sarah_fixture.py and use the reserved IDs 1..1000;
random rows start at RANDOM_ID_START. All DATETIME columns are stored in UTC.
"""
import hashlib
import json
import random
import uuid
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from itertools import accumulate
from pathlib import Path

from shared.config import (CATEGORIES, DEVICES, HISTORY_DAYS, PURCHASE_STATUSES, RANDOM_ID_START, RANDOM_ORDER_COUNT,
                           RETURN_POLICIES, SARAH_USER_ID, SEED, SEED_OFFSETS, SHIPPING_OPTIONS,
                           TAX_RATES, USER_ID_MAX, UTC, as_of_now, category_of, local_dt,
                           product_of_variant)
from shared import sarah_fixture as fx
from generator.db import mysql_conn, redis_client

D = Decimal
money = fx.money
NOW = as_of_now()                       # aware UTC; start of the dataset day (Chicago)
ABANDONED_CARTS = 150_000               # carts that never became an order
ACTIVE_CART_SHARE = 0.04                # share of random users with an open cart
RETURN_RATE = 0.07                      # share of delivered orders with a return
PURCHASED_SQL = ", ".join(f"'{s}'" for s in PURCHASE_STATUSES)     # constants, not user input
RECOMPUTE_USER_ORDER_STATS = f"""
UPDATE users u
LEFT JOIN (SELECT user_id, COUNT(*) AS n,
                  MAX(CASE WHEN status IN ({PURCHASED_SQL}) THEN placed_at END) AS last_purchase
           FROM orders GROUP BY user_id) o ON o.user_id = u.user_id
SET u.order_count = COALESCE(o.n, 0), u.last_purchase_at = o.last_purchase"""
CHECKOUT_GAP = timedelta(minutes=2)    # last add_to_cart is at least this long before the order
CART_LUA = Path(__file__).resolve().parent.parent / "redis" / "cart_refresh.lua"

FIRST = ["Olivia", "Liam", "Emma", "Noah", "Ava", "Ethan", "Mia", "Lucas", "Sofia", "Mason", "Isabella",
         "Logan", "Amelia", "James", "Harper", "Aiden", "Evelyn", "Elijah", "Abigail", "Daniel", "Emily",
         "Henry", "Ella", "Jacob", "Chloe", "Michael", "Grace", "Leo", "Nora", "Owen", "Zoe", "Ryan"]
LAST = ["Smith", "Garcia", "Nguyen", "Brown", "Martinez", "Davis", "Lopez", "Wilson", "Anderson",
        "Thomas", "Taylor", "Moore", "Jackson", "Lee", "Perez", "White", "Harris", "Clark", "Lewis",
        "Robinson", "Walker", "Young", "Allen", "King", "Wright", "Scott", "Torres", "Hill", "Patel"]
CITIES = {"IL": ["Chicago", "Evanston", "Naperville"], "TX": ["Austin", "Houston", "Dallas"],
          "CA": ["Los Angeles", "San Diego", "Oakland"], "NY": ["New York", "Buffalo", "Albany"],
          "WA": ["Seattle", "Spokane", "Tacoma"], "FL": ["Miami", "Orlando", "Tampa"],
          "MA": ["Boston", "Cambridge", "Worcester"], "GA": ["Atlanta", "Savannah", "Athens"]}
STATE_TZ = {"IL": "America/Chicago", "TX": "America/Chicago", "CA": "America/Los_Angeles",
            "NY": "America/New_York", "WA": "America/Los_Angeles", "FL": "America/New_York",
            "MA": "America/New_York", "GA": "America/New_York"}
STREETS = ["Oak St", "Maple Ave", "Cedar Ln", "Park Blvd", "Lake Dr", "Hill Rd", "Pine St", "Elm St"]
# Basket mix: first item's top-level category, then what else tends to go in the same order.
FIRST_CATEGORY = {1: 0.16, 2: 0.34, 3: 0.15, 4: 0.14, 5: 0.12, 6: 0.09}
COMPANIONS = {1: {4: 0.60, 1: 0.08, 6: 0.17, 2: 0.15},   # headphones -> mostly phone accessories
              2: {2: 0.75, 3: 0.10, 6: 0.15},
              3: {3: 0.60, 5: 0.25, 2: 0.15},
              4: {4: 0.40, 1: 0.45, 6: 0.15},
              5: {5: 0.60, 3: 0.30, 6: 0.10},
              6: {6: 0.70, 5: 0.15, 3: 0.15}}
HOUR_WEIGHTS = [0.4, 0.2, 0.1, 0.1, 0.1, 0.3, 0.8, 1.6, 2.4, 2.8, 3.0, 3.2,
                3.4, 3.2, 3.0, 3.0, 3.2, 3.6, 4.2, 4.6, 4.8, 4.2, 3.0, 1.4]


def naive(dt):
    """Aware UTC datetime -> naive UTC for MySQL DATETIME."""
    return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt


def epoch(dt):
    return int(dt.timestamp())


class Data:
    """Every table as a list of row tuples, in column order of COLUMNS."""
    COLUMNS = {
        "users": ["user_id", "email", "password_hash", "first_name", "last_name", "phone", "timezone",
                  "created_at"],
        "addresses": ["address_id", "user_id", "address_type", "line1", "line2", "city", "state",
                      "postal_code", "country", "is_default"],
        "payment_methods": ["payment_method_id", "user_id", "method_type", "provider", "provider_token",
                            "brand", "last4", "exp_month", "exp_year", "billing_address_id",
                            "is_default", "created_at"],
        "carts": ["cart_id", "user_id", "status", "created_device", "last_device", "revision",
                  "created_at", "updated_at"],
        "cart_items": ["cart_id", "variant_id", "quantity", "unit_price", "added_at"],
        "orders": ["order_id", "user_id", "cart_id", "shipping_address_id", "shipping_option_id",
                   "payment_method_id", "status", "subtotal", "tax_amount", "shipping_fee", "total_amount",
                   "placed_at", "expected_ship_date", "expected_delivery_date"],
        "order_items": ["order_item_id", "order_id", "variant_id", "product_id", "item_description",
                        "quantity", "unit_price", "line_total"],
        "payments": ["payment_id", "order_id", "payment_method_id", "amount", "currency", "status",
                     "idempotency_key", "provider_txn_id", "created_at"],
        "shipments": ["shipment_id", "order_id", "carrier", "tracking_number", "status", "shipped_at",
                      "delivered_at"],
        "returns": ["return_id", "order_id", "user_id", "resolution", "status", "return_shipping_option_id",
                    "return_tracking_number", "created_at", "updated_at"],
        "return_items": ["return_item_id", "return_id", "order_item_id", "quantity", "reason",
                         "restocking_fee", "refund_amount", "exchange_variant_id"],
        "refunds": ["refund_id", "return_id", "payment_id", "amount", "status", "provider_refund_id",
                    "created_at", "processed_at"],
        "return_status_history": ["return_id", "status", "changed_at", "note"],
    }

    def __init__(self):
        self.rows = {t: [] for t in self.COLUMNS}

    def add(self, table, **row):
        self.rows[table].append(tuple(row[c] for c in self.COLUMNS[table]))


# ------------------------------------------------------------------ catalog
def load_variants():
    """variant_id -> dict(product_id, top_category, price, label, size, color)."""
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT v.variant_id, v.product_id, v.price, p.name, v.size, v.color
                           FROM product_variants v JOIN products p ON p.product_id = v.product_id
                           WHERE p.status = 'active' AND v.is_active ORDER BY v.variant_id""")
            out = {}
            for vid, pid, price, name, size, color in cur.fetchall():
                label = " / ".join([name] + [x for x in (color, size) if x])
                out[vid] = dict(product_id=pid, cat=category_of(pid), price=D(price), label=label[:200],
                                size=size, color=color)
            return out
    finally:
        conn.close()


class Picker:
    """Chooses products with a long-tail (Zipf-like) popularity inside each top-level category."""

    def __init__(self, rng, variants):
        self.rng = rng
        self.variants_of = defaultdict(list)
        for vid, v in variants.items():
            self.variants_of[v["product_id"]].append(vid)
        by_cat = defaultdict(list)
        for pid in sorted(self.variants_of):
            by_cat[category_of(pid)].append(pid)
        self.products, self.cum = {}, {}
        for cid, pids in by_cat.items():
            rng.shuffle(pids)
            self.products[cid] = pids
            self.cum[cid] = list(accumulate(1 / (rank + 1) ** 1.1 for rank in range(len(pids))))

    def variant(self, cid):
        pid = self.rng.choices(self.products[cid], cum_weights=self.cum[cid])[0]
        return self.rng.choice(self.variants_of[pid])


def basket(rng, picker):
    cats, weights = zip(*FIRST_CATEGORY.items())
    first = rng.choices(cats, weights)[0]
    n = 1 + min(int(rng.expovariate(1.1)), 5)
    lines = {picker.variant(first): 1}
    comp = COMPANIONS[first]
    while len(lines) < n:
        cid = rng.choices(list(comp), list(comp.values()))[0]
        lines.setdefault(picker.variant(cid), 1)
    for vid in lines:
        r = rng.random()
        lines[vid] = 3 if r < 0.03 else 2 if r < 0.15 else 1
    return list(lines.items())


# ------------------------------------------------------------------- Sarah
def add_sarah(data, variants):
    s = fx.SARAH
    data.add("users", user_id=s["user_id"], email=s["email"], password_hash=fake_bcrypt("sarah"),
             first_name=s["first_name"], last_name=s["last_name"], phone="+1-312-555-0142",
             timezone=s["timezone"], created_at=naive(local_dt(s["created_days_ago"], "10:00")))
    a = fx.ADDRESS
    data.add("addresses", line2=None, **a)
    for pm in fx.PAYMENT_METHODS:
        data.add("payment_methods", billing_address_id=a["address_id"], is_default=pm["payment_method_id"] == 1,
                 created_at=naive(local_dt(s["created_days_ago"], "10:30")), **pm)

    orders = {o["order_id"]: o for o in fx.ORDERS}
    order_item_ids = {}
    next_item = 1
    for o in fx.ORDERS:
        placed = local_dt(o["days_ago"], o["time"])
        amt = fx.order_amounts(o)
        dates = fx.expected_dates(o)
        data.add("orders", order_id=o["order_id"], user_id=SARAH_USER_ID, cart_id=o["cart_id"],
                 shipping_address_id=a["address_id"], shipping_option_id=o["shipping"],
                 payment_method_id=o["pm"], status=o["status"], placed_at=naive(placed),
                 expected_ship_date=(placed + timedelta(days=dates["ship_days_after"])).date(),
                 expected_delivery_date=(placed + timedelta(days=dates["delivery_days_after"])).date(), **amt)
        for vid, qty in o["lines"]:
            price = fx.unit_price(vid)
            data.add("order_items", order_item_id=next_item, order_id=o["order_id"], variant_id=vid,
                     product_id=product_of_variant(vid), item_description=fx.variant_label(vid),
                     quantity=qty, unit_price=price, line_total=money(price * qty))
            order_item_ids[(o["order_id"], vid)] = next_item
            next_item += 1
        data.add("payments", payment_id=o["order_id"], order_id=o["order_id"], payment_method_id=o["pm"],
                 amount=amt["total_amount"], currency="USD",
                 status=fx.PAYMENT_STATUS.get(o["order_id"], "captured"),
                 idempotency_key=str(uuid.uuid5(uuid.NAMESPACE_URL, f"sarah/pay/{o['order_id']}")),
                 provider_txn_id=f"pi_sarah_{o['order_id']:04d}", created_at=naive(placed))
        carrier = SHIPPING_OPTIONS[o["shipping"]][2]
        shipped = placed + timedelta(days=1)
        delivered = o["status"] in ("delivered", "partially_returned", "returned")
        data.add("shipments", shipment_id=o["order_id"], order_id=o["order_id"], carrier=carrier,
                 tracking_number=f"{carrier[:2].upper()}SARAH{o['order_id']:06d}",
                 status="delivered" if delivered else "in_transit", shipped_at=naive(shipped),
                 delivered_at=naive(placed + timedelta(days=SHIPPING_OPTIONS[o["shipping"]][4])) if delivered else None)

    for c in fx.CARTS:
        created = local_dt(*c["created"])
        if c["order_id"]:
            lines = orders[c["order_id"]]["lines"]
            updated = local_dt(orders[c["order_id"]]["days_ago"], orders[c["order_id"]]["time"])
        else:
            lines = c["items"]
            last = c.get("events", [])[-1:] or [(c["created"][0], c["created"][1])]
            updated = local_dt(last[0][0], last[0][1]) if c.get("events") else created + timedelta(minutes=25)
        data.add("carts", cart_id=c["cart_id"], user_id=SARAH_USER_ID, status=c["status"],
                 created_device=c["devices"][0], last_device=c["devices"][1],
                 revision=c.get("revision", len(lines)), created_at=naive(created), updated_at=naive(updated))
        added = {e[4]: local_dt(e[0], e[1]) for e in c.get("events", [])}
        for vid, qty in lines:
            data.add("cart_items", cart_id=c["cart_id"], variant_id=vid, quantity=qty,
                     unit_price=fx.unit_price(vid), added_at=naive(added.get(vid, created)))

    for r in fx.RETURNS:
        created = local_dt(r["days_ago"], "11:00")
        last_status = r["history"][-1]
        data.add("returns", return_id=r["return_id"], order_id=r["order_id"], user_id=SARAH_USER_ID,
                 resolution=r["resolution"], status=r["status"],
                 return_shipping_option_id=r["return_shipping_option_id"],
                 return_tracking_number=f"USRET{r['return_id']:08d}", created_at=naive(created),
                 updated_at=naive(local_dt(last_status[1], "15:00")))
        for it in r["items"]:
            vid, qty = it["order_line"]
            m = fx.return_item_money(it, r["resolution"])
            data.add("return_items", return_item_id=it["return_item_id"], return_id=r["return_id"],
                     order_item_id=order_item_ids[(r["order_id"], vid)], quantity=qty, reason=it["reason"],
                     exchange_variant_id=it["exchange_variant_id"], **m)
        for i, (status, days_ago) in enumerate(r["history"]):
            data.add("return_status_history", return_id=r["return_id"], status=status,
                     changed_at=naive(local_dt(days_ago, f"{11 + i:02d}:00")), note=None)
        if "refund" in r:
            rf = r["refund"]
            amount = sum(fx.return_item_money(it, r["resolution"])["refund_amount"] for it in r["items"])
            data.add("refunds", refund_id=rf["refund_id"], return_id=r["return_id"], payment_id=rf["payment_id"],
                     amount=amount, status=rf["status"], provider_refund_id=f"re_sarah_{rf['refund_id']:04d}",
                     created_at=naive(local_dt(r["history"][-2][1], "15:00")),
                     processed_at=naive(local_dt(rf["days_ago"], "15:00")))


def item_times(trng, start, end, n):
    """Times the n items of a cart were added: first at `start`, last at `end`, the rest in between.
    Uses its own random stream, so every other generated value is unchanged."""
    if n == 1 or end <= start:
        return [start] * n
    span = (end - start).total_seconds()
    middle = sorted(start + timedelta(seconds=trng.uniform(0, span)) for _ in range(n - 2))
    return [start] + middle + [end]


def fake_bcrypt(seed):
    """60-character bcrypt-shaped placeholder; the generator never handles real passwords."""
    return "$2b$12$" + hashlib.sha256(seed.encode()).hexdigest()[:53]


# ------------------------------------------------------------------ random
def add_random(data, variants):
    rng = random.Random(SEED + SEED_OFFSETS["orders"])
    trng = random.Random(SEED + SEED_OFFSETS["carts"] + 100)      # cart_items.added_at only
    picker = Picker(random.Random(SEED + SEED_OFFSETS["carts"]), variants)
    users = list(range(SARAH_USER_ID + 1, USER_ID_MAX + 1))
    profile = {}                       # user_id -> (address_id, state, [payment_method_id])
    pm_id = RANDOM_ID_START
    for uid in users:
        first, last = rng.choice(FIRST), rng.choice(LAST)
        state = rng.choice(list(TAX_RATES))
        created = NOW - timedelta(days=rng.randint(HISTORY_DAYS + 1, HISTORY_DAYS + 900),
                                  minutes=rng.randint(0, 1439))
        data.add("users", user_id=uid, email=f"{first}.{last}.{uid}@example.com".lower(),
                 password_hash=fake_bcrypt(f"user{uid}"), first_name=first, last_name=last,
                 phone=f"+1-555-{rng.randint(100, 999)}-{rng.randint(1000, 9999)}", timezone=STATE_TZ[state],
                 created_at=naive(created))
        addr = RANDOM_ID_START + uid - 2
        data.add("addresses", address_id=addr, user_id=uid, address_type="shipping",
                 line1=f"{rng.randint(10, 9999)} {rng.choice(STREETS)}", line2=None,
                 city=rng.choice(CITIES[state]), state=state, postal_code=f"{rng.randint(10000, 99999)}",
                 country="US", is_default=True)
        pms = []
        for k in range(1 if rng.random() < 0.7 else 2):
            kind = rng.choices(["credit_card", "debit_card", "paypal", "bank_account"], [60, 15, 15, 10])[0]
            card = kind in ("credit_card", "debit_card")
            data.add("payment_methods", payment_method_id=pm_id, user_id=uid, method_type=kind,
                     provider="paypal" if kind == "paypal" else "stripe",
                     provider_token=f"tok_{uuid.UUID(int=rng.getrandbits(128)).hex[:24]}",
                     brand=rng.choice(["visa", "mastercard", "amex"]) if card else
                     ("PayPal" if kind == "paypal" else rng.choice(["Chase", "Wells Fargo", "Citi"])),
                     last4=f"{rng.randint(0, 9999):04d}" if kind != "paypal" else None,
                     exp_month=rng.randint(1, 12) if card else None,
                     exp_year=rng.randint(2027, 2031) if card else None,
                     billing_address_id=addr, is_default=k == 0, created_at=naive(created))
            pms.append(pm_id)
            pm_id += 1
        profile[uid] = (addr, state, pms)

    activity = list(accumulate(rng.lognormvariate(0, 1.1) for _ in users))
    days = list(range(0, HISTORY_DAYS))
    day_cum = list(accumulate(0.6 + 0.8 * (1 - d / HISTORY_DAYS) for d in days))
    hour_cum = list(accumulate(HOUR_WEIGHTS))
    ship_ids, ship_w = [1, 2, 3], [70, 22, 8]
    cart_id, item_id, ret_id, ret_item_id, refund_id = (RANDOM_ID_START,) * 5

    def when(day):
        t = NOW - timedelta(days=day) + timedelta(hours=rng.choices(range(24), cum_weights=hour_cum)[0],
                                                  minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))
        return t if t < NOW else NOW - timedelta(minutes=rng.randint(5, 600))

    # --- orders and the carts they came from
    for oid in range(RANDOM_ID_START, RANDOM_ID_START + RANDOM_ORDER_COUNT):
        uid = rng.choices(users, cum_weights=activity)[0]
        addr, state, pms = profile[uid]
        placed = when(rng.choices(days, cum_weights=day_cum)[0])
        age = NOW - placed
        lines = basket(rng, picker)
        ship = rng.choices(ship_ids, ship_w)[0]
        _, _, carrier, min_d, max_d, fee, _ = SHIPPING_OPTIONS[ship]
        if rng.random() < 0.02:
            status = "cancelled"
        elif age < timedelta(days=1):
            status = rng.choice(["pending", "paid"])
        elif age < timedelta(days=3):
            status = "paid"
        elif age < timedelta(days=1 + max_d):
            status = "shipped"
        else:
            status = "delivered"
        sub = money(sum(variants[v]["price"] * q for v, q in lines))
        tax = money(sub * D(str(TAX_RATES[state])))
        ship_fee = money(D(str(fee)))
        total = sub + tax + ship_fee
        pm = pms[0] if rng.random() < 0.85 else rng.choice(pms)

        devices = rng.choices(DEVICES, [30, 15, 40, 15], k=2) if rng.random() < 0.3 else [rng.choice(DEVICES)] * 2
        cart_created = placed - timedelta(minutes=rng.randint(3, 60 * 72))
        cart_created = max(cart_created, min(placed, NOW - timedelta(days=HISTORY_DAYS)))   # stay inside 12 months
        data.add("carts", cart_id=cart_id, user_id=uid, status="converted", created_device=devices[0],
                 last_device=devices[1], revision=len(lines), created_at=naive(cart_created),
                 updated_at=naive(placed))
        added = item_times(trng, cart_created, max(cart_created, placed - CHECKOUT_GAP), len(lines))
        for (vid, qty), at in zip(lines, added):
            data.add("cart_items", cart_id=cart_id, variant_id=vid, quantity=qty,
                     unit_price=variants[vid]["price"], added_at=naive(at))

        data.add("orders", order_id=oid, user_id=uid, cart_id=cart_id, shipping_address_id=addr,
                 shipping_option_id=ship, payment_method_id=pm, status=status, subtotal=sub, tax_amount=tax,
                 shipping_fee=ship_fee, total_amount=total, placed_at=naive(placed),
                 expected_ship_date=(placed + timedelta(days=1)).date(),
                 expected_delivery_date=(placed + timedelta(days=1 + max_d)).date())
        cart_id += 1
        items = []
        for vid, qty in lines:
            v = variants[vid]
            data.add("order_items", order_item_id=item_id, order_id=oid, variant_id=vid,
                     product_id=v["product_id"], item_description=v["label"], quantity=qty,
                     unit_price=v["price"], line_total=money(v["price"] * qty))
            items.append((item_id, vid, qty))
            item_id += 1

        pay_status = {"pending": "authorized", "cancelled": "failed"}.get(status, "captured")
        pay_idx = len(data.rows["payments"])
        data.add("payments", payment_id=oid, order_id=oid, payment_method_id=pm, amount=total, currency="USD",
                 status=pay_status, idempotency_key=str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                 provider_txn_id=f"pi_{oid:010d}", created_at=naive(placed))
        if status in ("shipped", "delivered"):
            shipped = placed + timedelta(days=1, hours=rng.randint(0, 8))
            delivered = shipped + timedelta(days=rng.randint(min_d, max_d)) if status == "delivered" else None
            data.add("shipments", shipment_id=oid, order_id=oid, carrier=carrier,
                     tracking_number=f"{carrier[:2].upper()}{oid:012d}",
                     status="delivered" if delivered else "in_transit", shipped_at=naive(shipped),
                     delivered_at=naive(delivered) if delivered else None)

        # --- returns on some delivered orders
        if status != "delivered" or rng.random() >= RETURN_RATE or NOW - delivered < timedelta(days=2):
            continue
        created = delivered + timedelta(days=rng.randint(1, 20), hours=rng.randint(0, 10))
        if created >= NOW:
            created = NOW - timedelta(hours=rng.randint(2, 30))
        returned = rng.sample(items, 2 if len(items) > 1 and rng.random() < 0.2 else 1)
        exchangeable = {}
        for oi, vid, qty in returned:
            v = variants[vid]
            if v["size"]:
                others = [x for x in picker.variants_of[v["product_id"]]
                          if x != vid and variants[x]["color"] == v["color"]]
                if others:
                    exchangeable[vid] = rng.choice(others)
        resolution = "exchange" if exchangeable and len(exchangeable) == len(returned) and rng.random() < 0.35 \
            else "refund"
        age_days = (NOW - created).days
        final = "exchanged" if resolution == "exchange" else "refunded"
        if rng.random() < 0.03:
            final = "rejected"
        chain = ["requested", "label_issued", "in_transit", "received", final]
        reached = 5 if age_days >= 8 else 4 if age_days >= 5 else 3 if age_days >= 3 else 2 if age_days >= 1 else 1
        steps = chain[:reached]
        rstatus = steps[-1]
        offsets = [0, 0, 1, 4, 5][:reached]
        for s, off in zip(steps, offsets):
            data.add("return_status_history", return_id=ret_id, status=s,
                     changed_at=naive(min(created + timedelta(days=off, minutes=10 * chain.index(s)), NOW)),
                     note=None)
        data.add("returns", return_id=ret_id, order_id=oid, user_id=uid, resolution=resolution, status=rstatus,
                 return_shipping_option_id=4,
                 return_tracking_number=f"USRET{ret_id:010d}" if reached >= 2 else None,
                 created_at=naive(created),
                 updated_at=naive(min(created + timedelta(days=offsets[-1], minutes=40), NOW)))
        refund_total = D("0.00")
        for oi, vid, qty in returned:
            line = variants[vid]["price"] * qty
            pct = D(str(RETURN_POLICIES[CATEGORIES[category_of(variants[vid]["product_id"])][4]][2]))
            fee = money(line * pct / 100)
            refund = money(line - fee) if resolution == "refund" and rstatus != "rejected" else D("0.00")
            refund_total += refund
            data.add("return_items", return_item_id=ret_item_id, return_id=ret_id, order_item_id=oi,
                     quantity=qty, reason=("wrong_size" if resolution == "exchange" else
                                           rng.choice(["damaged", "not_as_described", "changed_mind", "other"])),
                     restocking_fee=fee, refund_amount=refund,
                     exchange_variant_id=exchangeable.get(vid) if resolution == "exchange" else None)
            ret_item_id += 1
        fully = len(returned) == len(items) and resolution == "refund"
        if rstatus in ("received", "refunded") and resolution == "refund" and refund_total > 0:
            processed = rstatus == "refunded"
            data.add("refunds", refund_id=refund_id, return_id=ret_id, payment_id=oid, amount=refund_total,
                     status="processed" if processed else "pending",
                     provider_refund_id=f"re_{refund_id:010d}" if processed else None,
                     created_at=naive(min(created + timedelta(days=4), NOW)),
                     processed_at=naive(min(created + timedelta(days=5), NOW)) if processed else None)
            refund_id += 1
            if processed:
                p = list(data.rows["payments"][pay_idx])
                p[5] = "refunded" if fully else "partially_refunded"
                data.rows["payments"][pay_idx] = tuple(p)
        if rstatus != "rejected":
            o = list(data.rows["orders"][-1])
            o[6] = "returned" if fully and rstatus == "refunded" else "partially_returned"
            data.rows["orders"][-1] = tuple(o)
        ret_id += 1

    # --- carts that never converted: abandoned ones, plus at most one active cart per user
    for _ in range(ABANDONED_CARTS):
        uid = rng.choices(users, cum_weights=activity)[0]
        created = when(rng.choices(days, cum_weights=day_cum)[0])
        lines = basket(rng, picker)[:3]
        dev = rng.choice(DEVICES)
        updated = min(created + timedelta(minutes=rng.randint(1, 240)), NOW)
        data.add("carts", cart_id=cart_id, user_id=uid, status="abandoned", created_device=dev, last_device=dev,
                 revision=len(lines), created_at=naive(created), updated_at=naive(updated))
        for (vid, qty), at in zip(lines, item_times(trng, created, updated, len(lines))):
            data.add("cart_items", cart_id=cart_id, variant_id=vid, quantity=qty,
                     unit_price=variants[vid]["price"], added_at=naive(at))
        cart_id += 1

    for uid in rng.sample(users, int(len(users) * ACTIVE_CART_SHARE)):
        created = when(rng.randint(0, 20) if rng.random() < 0.8 else rng.randint(21, 60))
        updated = created + timedelta(hours=rng.randint(0, 96), minutes=rng.randint(0, 59))
        if updated >= NOW:
            updated = NOW - timedelta(minutes=rng.randint(1, 600))
        updated = max(updated, created)
        lines = basket(rng, picker)
        devs = [rng.choice(DEVICES), rng.choice(DEVICES)] if rng.random() < 0.35 else [rng.choice(DEVICES)] * 2
        data.add("carts", cart_id=cart_id, user_id=uid, status="active", created_device=devs[0],
                 last_device=devs[1], revision=len(lines) + rng.randint(0, 3), created_at=naive(created),
                 updated_at=naive(updated))
        for (vid, qty), at in zip(lines, item_times(trng, created, updated, len(lines))):
            data.add("cart_items", cart_id=cart_id, variant_id=vid, quantity=qty,
                     unit_price=variants[vid]["price"], added_at=naive(at))
        cart_id += 1


# ------------------------------------------------------------------ loaders
DELETE_ORDER = ["refunds", "return_status_history", "return_items", "returns", "shipments", "payments",
                "order_items", "orders", "cart_items", "carts", "payment_methods", "addresses", "users",
                "outbox_events"]


def load_mysql(data):
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for t in DELETE_ORDER:
                cur.execute(f"TRUNCATE TABLE {t}")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
            cur.execute("SET @disable_triggers = 1")       # bulk load; counters recomputed below
            for t in Data.COLUMNS:
                cols = Data.COLUMNS[t]
                sql = f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})"
                rows = data.rows[t]
                for i in range(0, len(rows), 5000):
                    cur.executemany(sql, rows[i:i + 5000])
            cur.execute(RECOMPUTE_USER_ORDER_STATS)
            cur.execute("SET @disable_triggers = NULL")
        conn.commit()
    finally:
        conn.close()


def load_redis(data, r=None):
    """Live carts (via redis/cart_refresh.lua). Sessions are loaded later by generator.sessions."""
    r = r if r is not None else redis_client()
    for pattern in ("cart:*", "user:*:cart"):
        for key in r.scan_iter(pattern, count=2000):
            r.delete(key)
    r.delete("carts:active")

    refresh = r.register_script(CART_LUA.read_text())
    carts = {row[0]: row for row in data.rows["carts"] if row[2] == "active"}
    items = defaultdict(dict)
    for cid, vid, qty, price, _ in data.rows["cart_items"]:
        if cid in carts:
            items[cid][str(vid)] = {"product_id": product_of_variant(vid), "qty": qty, "unit_price": str(price)}
    pipe = r.pipeline(transaction=False)
    for n, (cid, uid, status, cdev, ldev, rev, created, updated) in enumerate(carts.values(), start=1):
        meta = {"user_id": uid, "status": status, "created_device": cdev, "last_device": ldev,
                "created_at": created.isoformat()}
        updated_epoch = int(updated.replace(tzinfo=UTC).timestamp())
        refresh(keys=[f"cart:{cid}", f"cart:{cid}:items", "carts:active"],
                args=[rev, cid, updated_epoch, json.dumps(meta), json.dumps(items[cid])], client=pipe)
        pipe.set(f"user:{uid}:cart", cid)
        if n % 1000 == 0:
            pipe.execute()
    pipe.execute()

    return len(carts)


def main():
    variants = load_variants()
    data = Data()
    add_sarah(data, variants)
    add_random(data, variants)
    load_mysql(data)
    n_live = load_redis(data)
    rows = data.rows
    print(f"users: {len(rows['users'])}, orders: {len(rows['orders'])}, order_items: {len(rows['order_items'])}, "
          f"carts: {len(rows['carts'])} ({n_live} active), returns: {len(rows['returns'])}, "
          f"refunds: {len(rows['refunds'])}")


if __name__ == "__main__":
    main()
