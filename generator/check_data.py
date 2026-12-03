"""Checks the generated data against the Part 3 requirements, in all four stores.

Run after loading everything:  python -m generator.check_data
Prints one PASS/FAIL line per requirement and exits with status 1 if anything fails.
Neo4j is skipped (not failed) when it cannot be reached.
"""
import sys
from collections import defaultdict
from datetime import timedelta

from shared.config import PURCHASE_STATUSES, SARAH_USER_ID, SIX_MONTHS, UTC, as_of_now
from generator.db import mongo_db, mysql_conn, neo4j_driver, redis_client

NOW = as_of_now()
YEAR_AGO = NOW - timedelta(days=365)
MONTH_AGO = NOW - timedelta(days=30)
CART_TYPES = ["add_to_cart", "remove_from_cart", "checkout_start"]
REQUIRED_CATEGORIES = ["fashion", "headphones", "home-decor"]
failures = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f": {detail}" if detail else ""))
    if not ok:
        failures.append(label)


def section(title):
    print(f"\n{title}")


def utc(dt):
    """MongoDB returns naive UTC datetimes."""
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def main():
    conn = mysql_conn()
    cur = conn.cursor()
    cur.execute("SET time_zone = '+00:00'")

    def one(sql, args=None):
        cur.execute(sql, args)
        return cur.fetchone()

    def ids(sql, args=None):
        cur.execute(sql, args)
        return {r[0] for r in cur.fetchall()}

    db = mongo_db()
    r = redis_client()
    purchase = "(" + ", ".join(f"'{s}'" for s in PURCHASE_STATUSES) + ")"

    # ------------------------------------------------------------------ volumes
    section("1. Minimum volumes")
    users = one("SELECT COUNT(*) FROM users")[0]
    products = one("SELECT COUNT(*) FROM products")[0]
    orders = one("SELECT COUNT(*) FROM orders")[0]
    events = db.events.estimated_document_count()
    by_type = {d["_id"]: d["n"] for d in db.events.aggregate([{"$group": {"_id": "$type", "n": {"$sum": 1}}}])}
    check("users >= 10,000 (MySQL)", users >= 10_000, f"{users:,}")
    check("products >= 5,000 (MySQL)", products >= 5_000, f"{products:,}")
    check("products >= 5,000 (MongoDB catalog)", db.products.count_documents({}) >= 5_000,
          f"{db.products.count_documents({}):,}")
    check("orders >= 100,000 (MySQL)", orders >= 100_000, f"{orders:,}")
    check("user events >= 500,000 (MongoDB)", events >= 500_000, f"{events:,}")
    cart_actions = sum(by_type.get(t, 0) for t in CART_TYPES)
    check("events include views, searches, clicks and cart actions",
          all(by_type.get(t) for t in ("view", "search", "click")) and cart_actions > 0,
          ", ".join(f"{k} {v:,}" for k, v in sorted(by_type.items())))

    # ------------------------------------------------------------------ diversity
    section("2. Product diversity, sessions, carts, behaviour logs")
    cur.execute("""SELECT p.slug, COUNT(DISTINCT pr.product_id), COUNT(DISTINCT v.variant_id)
                   FROM categories p
                   JOIN categories c ON c.parent_id = p.category_id
                   JOIN products pr ON pr.category_id = c.category_id
                   JOIN product_variants v ON v.product_id = pr.product_id
                   WHERE p.parent_id IS NULL GROUP BY p.slug ORDER BY p.slug""")
    tops = {slug: (np, nv) for slug, np, nv in cur.fetchall()}
    check("several top-level categories", len(tops) >= 3, ", ".join(sorted(tops)))
    for slug in REQUIRED_CATEGORIES:
        keys = sorted({k for d in db.products.aggregate([
            {"$match": {"category.path.0": slug}},
            {"$project": {"k": {"$objectToArray": "$attributes"}}}, {"$unwind": "$k"},
            {"$group": {"_id": "$k.k"}}]) for k in [d["_id"]]})
        np_, nv = tops.get(slug, (0, 0))
        check(f"'{slug}' has products, variants and its own attributes", np_ > 0 and nv > np_ and keys,
              f"{np_:,} products, {nv:,} variants, attributes: {', '.join(keys)}")
    cart_status = dict(cur.execute("SELECT status, COUNT(*) FROM carts GROUP BY status") and cur.fetchall())
    live = r.zcard("carts:active")
    check("carts (MySQL) and live carts (Redis)", sum(cart_status.values()) > 0 and live > 0,
          ", ".join(f"{k} {v:,}" for k, v in sorted(cart_status.items())) + f"; Redis carts:active {live:,}")
    session_keys = sum(1 for _ in r.scan_iter("session:*", count=5000))
    session_users = sum(1 for _ in r.scan_iter("user:*:sessions", count=5000))
    check("login sessions (Redis)", session_keys > 0, f"{session_keys:,} sessions for {session_users:,} users")
    check("behaviour log (MongoDB events) with session ids", db.events.count_documents({"session_id": {"$exists": False}}) == 0,
          f"{len(db.events.distinct('session_id', {'ts': {'$gte': MONTH_AGO}})):,} distinct sessions in the past 30 days")

    # ------------------------------------------------------------------ timestamps
    section("3. Timestamps over the past 12 months, up to the dataset day")
    print(f"  dataset 'now' = {NOW.isoformat()} (start of ECOM_AS_OF in Chicago)")
    for label, sql in [("orders.placed_at", "SELECT MIN(placed_at), MAX(placed_at) FROM orders"),
                       ("carts.created_at", "SELECT MIN(created_at), MAX(created_at) FROM carts"),
                       ("cart_items.added_at", "SELECT MIN(added_at), MAX(added_at) FROM cart_items")]:
        lo, hi = one(sql)
        lo, hi = lo.replace(tzinfo=UTC), hi.replace(tzinfo=UTC)
        check(f"{label} within the past 12 months", YEAR_AGO <= lo and hi <= NOW, f"{lo:%Y-%m-%d} .. {hi:%Y-%m-%d %H:%M}")
    lo = utc(next(db.events.find({}, {"ts": 1}).sort("ts", 1).limit(1))["ts"])
    hi = utc(next(db.events.find({}, {"ts": 1}).sort("ts", -1).limit(1))["ts"])
    check("events.ts within the past 12 months", YEAR_AGO <= lo and hi < NOW, f"{lo:%Y-%m-%d} .. {hi:%Y-%m-%d %H:%M}")
    months = defaultdict(int)
    for d in db.events.aggregate([{"$group": {"_id": {"$dateToString": {"format": "%Y-%m", "date": "$ts",
                                                                      "timezone": "America/Chicago"}},
                                              "n": {"$sum": 1}}}]):
        months[d["_id"]] = d["n"]
    check("events in each of the past 12 months (Chicago time)", len(months) >= 12, " ".join(f"{k[2:]}:{v // 1000}k" for k, v in sorted(months.items())))
    o30 = one("SELECT COUNT(*) FROM orders WHERE placed_at >= %s", (MONTH_AGO.replace(tzinfo=None),))[0]
    c30 = one("SELECT COUNT(*) FROM carts WHERE created_at >= %s", (MONTH_AGO.replace(tzinfo=None),))[0]
    e30 = db.events.count_documents({"ts": {"$gte": MONTH_AGO, "$lt": NOW}})
    v6 = db.events.count_documents({"type": "view", "ts": {"$gte": NOW - SIX_MONTHS, "$lt": NOW}})
    check("data in the past 30 days", o30 and c30 and e30, f"{o30:,} orders, {c30:,} carts, {e30:,} events")
    check("views in the past six months", v6 > 0, f"{v6:,}")

    # ------------------------------------------------------------------ Sarah
    section("4. Sarah's history (user 1)")
    name = one("SELECT first_name, last_name FROM users WHERE user_id = %s", (SARAH_USER_ID,))
    check("user 1 is Sarah", name and name[0] == "Sarah", " ".join(name or []))
    n_orders = one(f"""SELECT COUNT(*) FROM orders WHERE user_id = %s AND status IN {purchase}
                       AND placed_at >= %s""", (SARAH_USER_ID, YEAR_AGO.replace(tzinfo=None)))[0]
    check(">= 5 orders in the past 12 months", n_orders >= 5, f"{n_orders}")
    hp = ids("""SELECT DISTINCT o.order_id FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                JOIN products p ON p.product_id = oi.product_id
                JOIN categories c ON c.category_id = p.category_id
                JOIN categories t ON t.category_id = c.parent_id
                WHERE o.user_id = %s AND t.slug = 'headphones'""", (SARAH_USER_ID,))
    check(">= 1 order with headphones", len(hp) >= 1, f"orders {sorted(hp)}")
    rets = one("SELECT COUNT(*) FROM returns WHERE user_id = %s", (SARAH_USER_ID,))[0]
    check(">= 1 return", rets >= 1, f"{rets}")
    sv = db.events.count_documents({"user_id": SARAH_USER_ID, "type": "view",
                                    "ts": {"$gte": NOW - SIX_MONTHS, "$lt": NOW}})
    recent = r.zcard(f"user:{SARAH_USER_ID}:recent")
    check("product views in the past six months", sv > 0 and recent > 0, f"{sv} view events, {recent} in Redis recently viewed")
    ss = db.events.count_documents({"user_id": SARAH_USER_ID, "type": "search", "ts": {"$gte": MONTH_AGO, "$lt": NOW}})
    check("searches in the past 30 days", ss > 0, f"{ss}")
    cur.execute("SELECT cart_id, status, created_device, last_device FROM carts WHERE user_id = %s", (SARAH_USER_ID,))
    sc = cur.fetchall()
    devices = sorted({d for c in sc for d in c[2:]})
    check("carts on >= 2 devices", len(devices) >= 2,
          f"{len(sc)} carts on {', '.join(devices)}; active cart: "
          + ", ".join(f"{c[0]} ({c[2]} -> {c[3]})" for c in sc if c[1] == "active"))
    sess = [r.hgetall("session:" + d) for d in r.smembers(f"user:{SARAH_USER_ID}:sessions")]
    check("signed in on >= 2 devices (Redis sessions)", len({s.get("device") for s in sess}) >= 2,
          ", ".join(sorted(s.get("device", "?") for s in sess)))

    # ------------------------------------------------------------------ identifiers
    section("5. Identifiers consistent across stores")
    my_users = ids("SELECT user_id FROM users")
    my_products = ids("SELECT product_id FROM products")
    my_variants = ids("SELECT variant_id FROM product_variants")
    my_carts = ids("SELECT cart_id FROM carts")
    mg_products = set(db.products.distinct("_id"))
    mg_variants = {v["variant_id"] for d in db.products.find({}, {"variants.variant_id": 1}) for v in d["variants"]}
    check("MongoDB products = MySQL products", mg_products == my_products, f"{len(mg_products):,}")
    check("MongoDB variants = MySQL product_variants", mg_variants == my_variants, f"{len(mg_variants):,}")
    ev_users = set(db.events.distinct("user_id"))
    ev_products = set(db.events.distinct("product_id")) - {None}
    ev_variants = set(db.events.distinct("variant_id")) - {None}
    ev_carts = set(db.events.distinct("cart_id")) - {None}
    check("event user_ids exist in MySQL", ev_users <= my_users, f"{len(ev_users):,} users")
    check("event product_ids exist in MySQL", ev_products <= my_products, f"{len(ev_products):,} products")
    check("event variant_ids exist in MySQL", ev_variants <= my_variants, f"{len(ev_variants):,} variants")
    check("cart event cart_ids exist in MySQL", ev_carts <= my_carts, f"{len(ev_carts):,} carts")
    owner = dict(cur.execute("SELECT cart_id, user_id FROM carts") and cur.fetchall())
    wrong = sum(1 for d in db.events.aggregate([
        {"$match": {"cart_id": {"$exists": True}}},
        {"$group": {"_id": {"c": "$cart_id", "u": "$user_id"}}}]) if owner.get(d["_id"]["c"]) != d["_id"]["u"])
    check("cart events belong to the cart's owner", wrong == 0, f"{wrong} mismatches")
    cur.execute("SELECT cart_id, variant_id FROM cart_items")
    items = set(cur.fetchall())
    added = {(d["_id"]["c"], d["_id"]["v"]) for d in db.events.aggregate([
        {"$match": {"type": "add_to_cart"}}, {"$group": {"_id": {"c": "$cart_id", "v": "$variant_id"}}}])}
    check("every MySQL cart item has an add_to_cart event", items <= added, f"{len(items - added)} missing")

    active = ids("SELECT cart_id FROM carts WHERE status = 'active'")
    redis_active = {int(x) for x in r.zrange("carts:active", 0, -1)}
    check("Redis carts:active = MySQL active carts", redis_active == active, f"{len(active)}")
    bad_owner = sum(1 for c in redis_active if int(r.hget(f"cart:{c}", "user_id") or 0) != owner.get(c))
    check("Redis cart owners match MySQL", bad_owner == 0, f"{bad_owner} mismatches")
    stock = {int(k.split(":")[1]) for k in r.scan_iter("stock:*", count=5000)}
    check("Redis stock:{variant_id} keys = MySQL variants", stock == my_variants, f"{len(stock):,}")
    viewed = {int(x) for x in r.zrange("product:views", 0, -1)}
    check("Redis product:views members exist in MySQL", viewed <= my_products, f"{len(viewed):,}")
    recent_users = {int(k.split(":")[1]) for k in r.scan_iter("user:*:recent", count=5000)}
    check("Redis recently viewed users exist in MySQL", recent_users <= my_users, f"{len(recent_users):,}")
    sessions = []
    for key in r.scan_iter("session:*", count=5000):
        sessions.append(r.hmget(key, "user_id", "session_id"))
    s_users = {int(u) for u, _ in sessions}
    check("Redis session users exist in MySQL", s_users <= my_users, f"{len(s_users):,}")
    ev_sessions = {(d["_id"]["u"], d["_id"]["s"]) for d in db.events.aggregate([
        {"$match": {"ts": {"$gte": MONTH_AGO}}}, {"$group": {"_id": {"u": "$user_id", "s": "$session_id"}}}])}
    linked = sum(1 for u, s in sessions if (int(u), s) in ev_sessions)
    check("Redis session_id = session_id on that user's events", linked == len(sessions),
          f"{linked:,} of {len(sessions):,}")

    try:
        driver = neo4j_driver()
        with driver.session() as s:
            graph = {row["label"]: row["n"] for row in s.run(
                "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n")}
            contains = s.run("MATCH ()-[r:CONTAINS]->() RETURN count(r) AS n").single()["n"]
            g_orders = {row["id"] for row in s.run("MATCH (o:Order) RETURN o.order_id AS id")}
        driver.close()
        p_orders = ids(f"SELECT order_id FROM orders WHERE status IN {purchase}")
        p_lines = one(f"""SELECT COUNT(DISTINCT oi.order_id, oi.product_id)
                          FROM order_items oi JOIN orders o ON o.order_id = oi.order_id
                          WHERE o.status IN {purchase}""")[0]
        check("Neo4j users = MySQL users", graph.get("User") == users, f"{graph.get('User'):,}")
        check("Neo4j products = MySQL products", graph.get("Product") == products, f"{graph.get('Product'):,}")
        check("Neo4j orders = MySQL purchase orders (same IDs)", g_orders == p_orders, f"{len(g_orders):,}")
        check("Neo4j CONTAINS = distinct (order, product) pairs in MySQL purchase orders", contains == p_lines,
              f"{contains:,} vs {p_lines:,}")
    except Exception as exc:                               # Neo4j not running
        print(f"  SKIP  Neo4j checks ({type(exc).__name__}: {exc})")

    conn.close()
    print(f"\n{'All checks passed.' if not failures else f'{len(failures)} check(s) failed: ' + '; '.join(failures)}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
