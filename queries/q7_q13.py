"""Part 2, tasks 7-13.

Run from the repo root (after loading the data, including generator.commerce and generator.graph):
    python -m queries.q7_q13            # all seven tasks
    python -m queries.q7_q13 7 12       # only tasks 7 and 12
    python -m queries.q7_q13 --explain  # also print execution plans

"Now" is the start of the dataset day (ECOM_AS_OF), as in q1_q6.
MySQL DATETIME columns are stored in UTC.
"""
import json
import sys
from collections import OrderedDict
from datetime import datetime, timedelta
from decimal import Decimal

from shared.config import PURCHASE_STATUSES, SARAH_USER_ID, UTC, as_of_now
from generator.db import mysql_conn, neo4j_driver, redis_client
from queries.common import header, mysql_plan, show, timed

THIRTY_DAYS = timedelta(days=30)
PURCHASED = ", ".join(f"'{s}'" for s in PURCHASE_STATUSES)   # constants from config, not user input


def rows(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def utc_naive(dt):
    return dt.astimezone(UTC).replace(tzinfo=None)


# ------------------------------------------------------------- Q7 (Redis, MySQL check)
def q7_redis(r):
    """Live carts: carts:active (ZSET by last update) -> cart:{id} (HASH) + cart:{id}:items (HASH)."""
    ids = r.zrevrange("carts:active", 0, -1)
    pipe = r.pipeline(transaction=False)
    for cid in ids:
        pipe.hmget(f"cart:{cid}", "user_id", "last_device", "updated_at")
        pipe.hvals(f"cart:{cid}:items")
    replies = pipe.execute()
    out = []
    for cid, (user_id, device, updated), items in zip(ids, replies[0::2], replies[1::2]):
        items = [json.loads(i) for i in items]
        out.append({"cart_id": int(cid), "user_id": int(user_id), "last_device": device,
                    "updated_at": datetime.fromtimestamp(int(updated), UTC).replace(tzinfo=None),
                    "line_items": len(items),
                    "units": sum(i["qty"] for i in items),
                    "total": sum(Decimal(i["unit_price"]) * i["qty"] for i in items)})
    return out


Q7_SQL = """
SELECT c.cart_id, c.user_id, c.last_device, c.updated_at,
       COUNT(*)                         AS line_items,
       SUM(ci.quantity)                 AS units,
       SUM(ci.quantity * ci.unit_price) AS total
FROM carts c
JOIN cart_items ci ON ci.cart_id = c.cart_id
WHERE c.status = 'active'
GROUP BY c.cart_id, c.user_id, c.last_device, c.updated_at
ORDER BY c.updated_at DESC, c.cart_id
"""


# ------------------------------------------------------------------ Q8 (MySQL)
Q8_SQL = """
SELECT o.order_id, o.placed_at, o.status,
       so.name AS shipping_option, so.carrier,
       pm.method_type, pm.brand, pm.last4,
       o.subtotal, o.tax_amount, o.shipping_fee, o.total_amount,
       s.status AS shipment_status, s.tracking_number,
       oi.order_item_id, oi.variant_id, oi.item_description, oi.quantity, oi.unit_price, oi.line_total
FROM orders o
JOIN shipping_options so ON so.shipping_option_id = o.shipping_option_id
JOIN payment_methods pm  ON pm.payment_method_id = o.payment_method_id
JOIN order_items oi      ON oi.order_id = o.order_id
LEFT JOIN shipments s    ON s.order_id = o.order_id
WHERE o.user_id = %s
ORDER BY o.placed_at DESC, oi.order_item_id
"""


def q8(conn):
    """One row per order item from MySQL; nested into one record per order here."""
    orders = OrderedDict()
    for r in rows(conn, Q8_SQL, (SARAH_USER_ID,)):
        o = orders.setdefault(r["order_id"], {
            "order_id": r["order_id"], "placed_at": r["placed_at"], "status": r["status"],
            "payment_method": f"{r['method_type']} ({r['brand']} ending {r['last4']})",
            "shipping_option": f"{r['shipping_option']} ({r['carrier']})",
            "shipment": f"{r['shipment_status']} {r['tracking_number']}" if r["shipment_status"] else None,
            "subtotal": r["subtotal"], "tax": r["tax_amount"], "shipping_fee": r["shipping_fee"],
            "total": r["total_amount"], "items": []})
        o["items"].append({"variant_id": r["variant_id"], "description": r["item_description"],
                           "quantity": r["quantity"], "unit_price": r["unit_price"],
                           "line_total": r["line_total"]})
    return list(orders.values())


# ------------------------------------------------------------------ Q9 (MySQL)
Q9_SQL = """
SELECT r.return_id, r.order_id, r.created_at AS requested_at, r.resolution, r.status AS return_status,
       oi.item_description, ri.quantity, ri.reason,
       ri.refund_amount, ri.restocking_fee,
       CONCAT_WS(' / ', xv.color, xv.size) AS exchanged_for,
       rf.status AS refund_status, rf.processed_at AS refund_processed_at
FROM returns r
JOIN return_items ri         ON ri.return_id = r.return_id
JOIN order_items oi          ON oi.order_item_id = ri.order_item_id
LEFT JOIN product_variants xv ON xv.variant_id = ri.exchange_variant_id
LEFT JOIN refunds rf         ON rf.return_id = r.return_id
WHERE r.user_id = %s
ORDER BY r.created_at DESC, ri.return_item_id
"""


# ------------------------------------------------------------------ Q10 (MySQL)
Q10_SQL = f"""
WITH purchases AS (
    SELECT placed_at, LAG(placed_at) OVER (ORDER BY placed_at) AS previous
    FROM orders
    WHERE user_id = %s AND status IN ({PURCHASED})
)
SELECT COUNT(*) + 1                              AS purchases,
       ROUND(AVG(DATEDIFF(placed_at, previous)), 1) AS avg_days_between,
       GROUP_CONCAT(DATEDIFF(placed_at, previous) ORDER BY placed_at SEPARATOR ', ') AS gaps_days
FROM purchases
WHERE previous IS NOT NULL
"""


# ------------------------------------------------------------------ Q11 (MySQL)
Q11_SQL = """
SELECT COUNT(*)                                             AS carts_created,
       SUM(o.order_id IS NULL)                              AS never_converted,
       ROUND(100 * SUM(o.order_id IS NULL) / COUNT(*), 2)   AS pct_never_converted,
       SUM(o.order_id IS NULL AND c.status = 'abandoned')   AS abandoned,
       SUM(o.order_id IS NULL AND c.status = 'active')      AS still_active
FROM carts c
LEFT JOIN orders o ON o.cart_id = c.cart_id
WHERE c.created_at >= %s AND c.created_at < %s
"""


# ------------------------------------------------------- Q12 (Neo4j, MySQL check)
Q12_CYPHER = """
MATCH (:Category {slug: 'headphones'})<-[:CHILD_OF]-(:Category)<-[:IN_CATEGORY]-(:Product)
      <-[:CONTAINS]-(o:Order)
WITH DISTINCT o
MATCH (o)-[:CONTAINS]->(p:Product)-[:IN_CATEGORY]->(:Category)-[:CHILD_OF]->(top:Category)
WHERE top.slug <> 'headphones'
RETURN p.product_id AS product_id, p.name AS name, top.slug AS category,
       count(DISTINCT o) AS orders_with_headphones
ORDER BY orders_with_headphones DESC, product_id
LIMIT 3
"""

Q12_SQL = f"""
SELECT oi.product_id, p.name, top.slug AS category, COUNT(DISTINCT oi.order_id) AS orders_with_headphones
FROM order_items oi
JOIN orders o       ON o.order_id = oi.order_id AND o.status IN ({PURCHASED})
JOIN products p     ON p.product_id = oi.product_id
JOIN categories c   ON c.category_id = p.category_id
JOIN categories top ON top.category_id = c.parent_id
WHERE top.slug <> 'headphones'
  AND oi.order_id IN (SELECT oi2.order_id
                      FROM order_items oi2
                      JOIN products p2   ON p2.product_id = oi2.product_id
                      JOIN categories c2 ON c2.category_id = p2.category_id
                      JOIN categories t2 ON t2.category_id = c2.parent_id
                      WHERE t2.slug = 'headphones')
GROUP BY oi.product_id, p.name, top.slug
ORDER BY orders_with_headphones DESC, oi.product_id
LIMIT 3
"""


def q12_neo4j(driver):
    with driver.session() as session:
        return session.run(Q12_CYPHER).data()


# ------------------------------------------------------------------ Q13 (MySQL)
Q13_SQL = f"""
SELECT u.user_id,
       CONCAT(u.first_name, ' ', u.last_name)                         AS name,
       COUNT(o.order_id)                                              AS total_orders,
       MAX(CASE WHEN o.status IN ({PURCHASED}) THEN o.placed_at END)  AS last_purchase_at,
       DATEDIFF(%s, MAX(CASE WHEN o.status IN ({PURCHASED}) THEN o.placed_at END)) AS days_since_last_purchase
FROM users u
LEFT JOIN orders o ON o.user_id = u.user_id
GROUP BY u.user_id, u.first_name, u.last_name
ORDER BY u.user_id
"""


# -------------------------------------------------------------------- runner
def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    tasks = {int(a) for a in args} or set(range(7, 14))
    explain = "--explain" in sys.argv
    conn, r = mysql_conn(), redis_client()
    with conn.cursor() as cur:
        cur.execute("SET time_zone = '+00:00'")
    now = as_of_now()
    now_utc = utc_naive(now)
    print(f"'now' = {now.isoformat()} (start of ECOM_AS_OF day)")

    if 7 in tasks:
        ms, live = timed(lambda: q7_redis(r))
        header(f"Q7 active carts (Redis live carts): {len(live)} carts", ms)
        show([dict(c, total=str(c["total"])) for c in live], 5)
        sarah = [c for c in live if c["user_id"] == SARAH_USER_ID]
        print("    Sarah's cart:", sarah)
        ms, durable = timed(lambda: rows(conn, Q7_SQL))
        same = ({c["cart_id"]: (c["last_device"], c["updated_at"], c["units"], c["total"]) for c in live} ==
                {c["cart_id"]: (c["last_device"], c["updated_at"], int(c["units"]), c["total"]) for c in durable})
        print(f"    MySQL durable copy: {ms:.1f} ms, same carts/devices/units/totals: {same}")
        if explain:
            print(mysql_plan(conn, Q7_SQL))

    if 8 in tasks:
        ms, res = timed(lambda: q8(conn))
        header(f"Q8 Sarah's orders: {len(res)} orders", ms)
        for o in res:
            print(f"    order {o['order_id']} {o['placed_at']:%Y-%m-%d} {o['status']:<18} "
                  f"pay={o['payment_method']}  ship={o['shipping_option']}  total={o['total']}  "
                  f"shipment={o['shipment']}")
            for it in o["items"]:
                print(f"        {it['quantity']} x {it['description']} @ {it['unit_price']} = {it['line_total']}")
        if explain:
            print(mysql_plan(conn, Q8_SQL, (SARAH_USER_ID,)))

    if 9 in tasks:
        ms, res = timed(lambda: rows(conn, Q9_SQL, (SARAH_USER_ID,)))
        header(f"Q9 Sarah's returned items: {len(res)} items", ms)
        show(res)
        if explain:
            print(mysql_plan(conn, Q9_SQL, (SARAH_USER_ID,)))

    if 10 in tasks:
        ms, res = timed(lambda: rows(conn, Q10_SQL, (SARAH_USER_ID,)))
        header("Q10 average days between Sarah's purchases", ms)
        show(res)
        if explain:
            print(mysql_plan(conn, Q10_SQL, (SARAH_USER_ID,)))

    if 11 in tasks:
        params = (utc_naive(now - THIRTY_DAYS), now_utc)
        ms, res = timed(lambda: rows(conn, Q11_SQL, params))
        header("Q11 carts created in the past 30 days that never converted", ms)
        show(res)
        if explain:
            print(mysql_plan(conn, Q11_SQL, params))

    if 12 in tasks:
        driver = neo4j_driver()
        try:
            ms, res = timed(lambda: q12_neo4j(driver))
            header("Q12 top 3 products bought in the same order as headphones (Neo4j)", ms)
            show(res)
            if explain:
                with driver.session() as s:
                    plan = s.run("PROFILE " + Q12_CYPHER).consume().profile
                print(neo4j_plan(plan))
        finally:
            driver.close()
        ms, check = timed(lambda: rows(conn, Q12_SQL))
        same = [x["product_id"] for x in res] == [x["product_id"] for x in check]
        print(f"    MySQL version: {ms:.1f} ms, same answer: {same}")
        show(check)

    if 13 in tasks:
        ms, res = timed(lambda: rows(conn, Q13_SQL, (now_utc,)))
        header(f"Q13 days since last purchase and total orders, per user: {len(res)} users", ms)
        show(res, 5)
        print("    Sarah:", [x for x in res if x["user_id"] == SARAH_USER_ID])
        never = sum(1 for x in res if x["last_purchase_at"] is None)
        print(f"    users with no purchase yet: {never}")
        fast = {x["user_id"]: x["order_count"] for x in rows(conn, "SELECT user_id, order_count FROM users")}
        same = all(fast[x["user_id"]] == x["total_orders"] for x in res)
        print(f"    users.order_count (denormalized, kept by trigger) matches total_orders: {same}")
        if explain:
            print(mysql_plan(conn, Q13_SQL, (now_utc,)))

    conn.close()


def neo4j_plan(plan):
    """PROFILE tree, one operator per line. The root operator (ProduceResults) reads nothing itself,
    so the query's db hits are the sum over the whole tree."""
    def total(op):
        return op.get("dbHits", 0) + sum(total(c) for c in op.get("children", []))

    lines = [f"    db hits (whole plan): {total(plan)} | rows: {plan.get('rows')}"]

    def walk(op, depth):
        lines.append(f"    {'  ' * depth}{op.get('operatorType', '?')}: db hits {op.get('dbHits', 0)}, "
                     f"rows {op.get('rows', 0)}")
        for c in op.get("children", []):
            walk(c, depth + 1)

    walk(plan, 0)
    return "\n".join(lines)


if __name__ == "__main__":
    main()
