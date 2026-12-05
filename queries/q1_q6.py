"""Part 2, tasks 1-6.

Run from the repo root (after loading the data):
    python -m queries.q1_q6            # all six tasks
    python -m queries.q1_q6 3 5        # only tasks 3 and 5
    python -m queries.q1_q6 --explain  # also print execution plans

"Now" is the start of the dataset day (ECOM_AS_OF) so the 30-day / 6-month windows
match the generated data no matter when the queries are run.
"""
import sys
from datetime import timedelta

from shared.config import SARAH_USER_ID, SIX_MONTHS, as_of_now
from generator.db import mongo_db, mysql_conn, redis_client
from queries.common import header, mongo_agg_plan, mongo_find_plan, mysql_plan, show, timed

THIRTY_DAYS = timedelta(days=30)


# ---------------------------------------------------------------- Q1 (MongoDB)
Q1_FILTER = {"category.path": "fashion"}
Q1_PROJECTION = {"_id": 0, "product_id": 1, "name": 1, "brand.name": 1, "category.slug": 1,
                 "attributes": 1, "variants.sku": 1, "variants.size": 1, "variants.color": 1,
                 "variants.color_family": 1}


def q1(db):
    return list(db.products.find(Q1_FILTER, Q1_PROJECTION).sort("product_id", 1))


# ------------------------------------------------------- Q2 (Redis + MongoDB)
def q2_redis(db, r, now):
    """Redis keeps each user's recent views (score = epoch ms); names come from MongoDB."""
    since_ms = int((now - SIX_MONTHS).timestamp() * 1000)
    recent = r.zrevrangebyscore(f"user:{SARAH_USER_ID}:recent", "+inf", since_ms,
                                start=0, num=5, withscores=True)
    ids = [int(pid) for pid, _ in recent]
    names = {d["_id"]: d["name"] for d in db.products.find({"_id": {"$in": ids}}, {"name": 1})}
    return [{"product_id": pid, "name": names.get(pid), "last_viewed_ms": int(score)}
            for pid, score in ((int(p), s) for p, s in recent)]


def q2_pipeline(now):
    return [
        {"$match": {"user_id": SARAH_USER_ID, "type": "view", "ts": {"$gte": now - SIX_MONTHS}}},
        {"$sort": {"ts": -1}},
        {"$group": {"_id": "$product_id", "last_viewed": {"$first": "$ts"}}},
        {"$sort": {"last_viewed": -1}},
        {"$limit": 5},
        {"$lookup": {"from": "products", "localField": "_id", "foreignField": "_id", "as": "p"}},
        {"$project": {"_id": 0, "product_id": "$_id", "last_viewed": 1,
                      "name": {"$arrayElemAt": ["$p.name", 0]}}},
    ]


def q2_mongo(db, now):
    """Same answer straight from the event log (the source of truth)."""
    return list(db.events.aggregate(q2_pipeline(now)))


# ------------------------------------------------------------------ Q3 (MySQL)
Q3_SQL = """
SELECT p.product_id, p.name, v.variant_id, v.sku, v.size, v.color,
       i.quantity_on_hand, i.quantity_reserved, i.quantity_available
FROM inventory i
JOIN product_variants v ON v.variant_id = i.variant_id
JOIN products p         ON p.product_id = v.product_id
WHERE i.quantity_available < 5
ORDER BY i.quantity_available, v.variant_id
"""


def q3(conn):
    with conn.cursor() as cur:
        cur.execute(Q3_SQL)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


# ------------------------------------------------------- Q4 (MongoDB + Redis)
BLUE_OR_L = {"$or": [{"color_family": "blue"}, {"size": "L"}]}
Q4_PIPELINE = [
    {"$match": {"category.path": "fashion", "variants": {"$elemMatch": BLUE_OR_L}}},
    {"$project": {"_id": 0, "product_id": 1, "name": 1, "variants": {"$filter": {
        "input": "$variants", "as": "v",
        "cond": {"$or": [{"$eq": ["$$v.color_family", "blue"]}, {"$eq": ["$$v.size", "L"]}]}}}}},
    {"$sort": {"product_id": 1}},
]


def q4(db, r):
    """Matching variants from MongoDB, kept only if Redis shows units available."""
    products = list(db.products.aggregate(Q4_PIPELINE))
    vids = [v["variant_id"] for p in products for v in p["variants"]]
    stock = dict(zip(vids, (int(s or 0) for s in r.mget([f"stock:{v}" for v in vids])))) if vids else {}
    result = []
    for p in products:
        in_stock = [dict(v, available=stock[v["variant_id"]]) for v in p["variants"]
                    if stock[v["variant_id"]] > 0]
        if in_stock:
            result.append({"product_id": p["product_id"], "name": p["name"], "variants": in_stock})
    return result, len(products)


# ------------------------------------------------------- Q5 (MongoDB / Redis)
Q5_PIPELINE = [
    {"$match": {"type": "view"}},
    {"$group": {"_id": "$product_id", "views": {"$sum": 1}}},
    {"$sort": {"views": -1, "_id": 1}},
]


def with_unviewed(rows, names):
    """Every product page, so the catalog products that were never viewed are listed last with 0 views."""
    seen = {x["product_id"] for x in rows}
    return rows + [{"product_id": pid, "name": name, "views": 0}
                   for pid, name in sorted(names.items()) if pid not in seen]


def q5_mongo(db):
    counts = list(db.events.aggregate(Q5_PIPELINE))
    names = {d["_id"]: d["name"] for d in db.products.find({}, {"name": 1})}
    rows = [{"product_id": c["_id"], "name": names.get(c["_id"]), "views": c["views"]} for c in counts]
    return with_unviewed(rows, names)


def q5_redis(db, r):
    counts = r.zrevrange("product:views", 0, -1, withscores=True)
    names = {d["_id"]: d["name"] for d in db.products.find({}, {"name": 1})}
    rows = [{"product_id": int(p), "name": names.get(int(p)), "views": int(n)} for p, n in counts]
    return with_unviewed(rows, names)


# ------------------------------------------------------- Q6 (MySQL + MongoDB)
def sarah_timezone(conn):
    """Sarah's timezone from MySQL users (loaded by generator.commerce)."""
    with conn.cursor() as cur:
        cur.execute("SELECT timezone FROM users WHERE user_id = %s", (SARAH_USER_ID,))
        row = cur.fetchone()
    if row is None:
        raise SystemExit("Sarah (user 1) is not in MySQL users; run `python -m generator.commerce` first.")
    return row[0]


def q6_pipeline(now, tz):
    return [
        {"$match": {"user_id": SARAH_USER_ID, "type": "search", "ts": {"$gte": now - THIRTY_DAYS}}},
        {"$project": {"term": {"$toLower": {"$trim": {"input": "$query"}}},
                      "hour": {"$hour": {"date": "$ts", "timezone": tz}}}},
        {"$project": {"term": 1, "period": {"$switch": {"branches": [
            {"case": {"$lt": ["$hour", 6]}, "then": "night"},
            {"case": {"$lt": ["$hour", 12]}, "then": "morning"},
            {"case": {"$lt": ["$hour", 18]}, "then": "afternoon"}], "default": "evening"}}}},
        {"$facet": {
            "by_term": [{"$group": {"_id": "$term", "searches": {"$sum": 1}}},
                        {"$sort": {"searches": -1, "_id": 1}}],
            "by_period": [{"$group": {"_id": "$period", "searches": {"$sum": 1}}},
                          {"$sort": {"searches": -1, "_id": 1}}],
            "by_term_and_period": [{"$group": {"_id": {"term": "$term", "period": "$period"},
                                               "searches": {"$sum": 1}}},
                                   {"$sort": {"_id.term": 1, "_id.period": 1}}],
        }},
    ]


def q6(db, conn, now):
    tz = sarah_timezone(conn)
    return tz, list(db.events.aggregate(q6_pipeline(now, tz)))[0]


# -------------------------------------------------------------------- runner
def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    tasks = {int(a) for a in args} or {1, 2, 3, 4, 5, 6}
    explain = "--explain" in sys.argv
    db, r, conn = mongo_db(), redis_client(), mysql_conn()
    now = as_of_now()
    print(f"'now' = {now.isoformat()} (start of ECOM_AS_OF day)")

    if 1 in tasks:
        ms, rows = timed(lambda: q1(db))
        header(f"Q1 fashion products with attributes: {len(rows)} products", ms)
        show(rows, 3)
        if explain:
            print("    plan:", mongo_find_plan(db, "products", Q1_FILTER, Q1_PROJECTION, {"product_id": 1}))

    if 2 in tasks:
        ms, rows = timed(lambda: q2_redis(db, r, now))
        header("Q2 Sarah's last five viewed products, past 6 months (Redis + MongoDB)", ms)
        show(rows)
        ms, check = timed(lambda: q2_mongo(db, now))
        same = [x["product_id"] for x in rows] == [x["product_id"] for x in check]
        print(f"    MongoDB event-log version: {ms:.1f} ms, same answer: {same}")
        if explain:
            print("    plan:", mongo_agg_plan(db, "events", q2_pipeline(now)))

    if 3 in tasks:
        ms, rows = timed(lambda: q3(conn))
        header(f"Q3 variants with fewer than 5 units available: {len(rows)} variants", ms)
        show(rows)
        if explain:
            print(mysql_plan(conn, Q3_SQL))

    if 4 in tasks:
        ms, (rows, matched) = timed(lambda: q4(db, r))
        header(f"Q4 fashion in blue or size L: {matched} products match, {len(rows)} have one in stock", ms)
        show(rows, 3)
        if explain:
            print("    plan:", mongo_agg_plan(db, "products", Q4_PIPELINE))

    if 5 in tasks:
        ms, rows = timed(lambda: q5_mongo(db))
        viewed = sum(1 for x in rows if x["views"])
        header(f"Q5 page views per product (MongoDB aggregation): {len(rows)} products, "
               f"{viewed} viewed, {len(rows) - viewed} with 0 views", ms)
        show(rows)
        ms, fast = timed(lambda: q5_redis(db, r))
        same = {x["product_id"]: x["views"] for x in rows} == {x["product_id"]: x["views"] for x in fast}
        print(f"    Redis product:views version: {ms:.1f} ms, same counts: {same}")
        if explain:
            print("    plan:", mongo_agg_plan(db, "events", Q5_PIPELINE))

    if 6 in tasks:
        ms, (tz, res) = timed(lambda: q6(db, conn, now))
        total = sum(x["searches"] for x in res["by_term"])
        header(f"Q6 Sarah's searches, past 30 days ({total} searches, timezone {tz})", ms)
        print("    by frequency:", [(x["_id"], x["searches"]) for x in res["by_term"]])
        print("    by time of day:", [(x["_id"], x["searches"]) for x in res["by_period"]])
        print("    term x period:", [(x["_id"]["term"], x["_id"]["period"], x["searches"])
                                     for x in res["by_term_and_period"]])
        if explain:
            print("    plan:", mongo_agg_plan(db, "events", q6_pipeline(now, tz)))

    conn.close()


if __name__ == "__main__":
    main()
