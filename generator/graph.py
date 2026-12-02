"""Step 4: MySQL -> Neo4j (users, categories, brands, products, purchase orders).

Needs steps 1-2 (catalog, commerce) in MySQL. Run from the repo root:  python -m generator.graph
Only orders that count as a purchase (PURCHASE_STATUSES) become (:Order) nodes, so the
co-purchase query (task 12) never counts cancelled or unpaid orders.
"""
from collections import defaultdict
from pathlib import Path

from shared.config import PURCHASE_STATUSES
from generator.db import mysql_conn, neo4j_driver

BATCH = 5_000
CONSTRAINTS = Path(__file__).resolve().parent.parent / "graph" / "constraints.cypher"

LOAD = {
    "users": "UNWIND $rows AS r CREATE (:User {user_id: r.user_id, name: r.name, timezone: r.tz})",
    "categories": "UNWIND $rows AS r CREATE (:Category {category_id: r.id, slug: r.slug, name: r.name})",
    "category_parents": """UNWIND $rows AS r
                           MATCH (c:Category {category_id: r.id}), (p:Category {category_id: r.parent})
                           CREATE (c)-[:CHILD_OF]->(p)""",
    "brands": "UNWIND $rows AS r CREATE (:Brand {brand_id: r.id, name: r.name})",
    "products": """UNWIND $rows AS r
                   MATCH (c:Category {category_id: r.cat}), (b:Brand {brand_id: r.brand})
                   CREATE (p:Product {product_id: r.id, name: r.name, price: r.price})
                   CREATE (p)-[:IN_CATEGORY]->(c), (p)-[:MADE_BY]->(b)""",
    "orders": """UNWIND $rows AS r
                 MATCH (u:User {user_id: r.uid})
                 CREATE (u)-[:PLACED]->(:Order {order_id: r.oid, placed_at: r.ts, total: r.total,
                                                status: r.status})""",
    "contains": """UNWIND $rows AS r
                   MATCH (o:Order {order_id: r.oid}), (p:Product {product_id: r.pid})
                   CREATE (o)-[:CONTAINS {quantity: r.q, unit_price: r.price}]->(p)""",
}


def read_mysql():
    conn = mysql_conn()
    statuses = ", ".join(["%s"] * len(PURCHASE_STATUSES))
    try:
        with conn.cursor() as cur:
            def q(sql, params=()):
                cur.execute(sql, params)
                return cur.fetchall()

            cur.execute("SET time_zone = '+00:00'")      # placed_at is stored in UTC
            data = {
                "users": [dict(user_id=u, name=f"{f} {l}", tz=tz)
                          for u, f, l, tz in q("SELECT user_id, first_name, last_name, timezone FROM users")],
                "categories": [dict(id=c, slug=s, name=n)
                               for c, s, n in q("SELECT category_id, slug, name FROM categories")],
                "category_parents": [dict(id=c, parent=p) for c, p in
                                     q("SELECT category_id, parent_id FROM categories WHERE parent_id IS NOT NULL")],
                "brands": [dict(id=b, name=n) for b, n in q("SELECT brand_id, name FROM brands")],
                "products": [dict(id=p, cat=c, brand=b, name=n, price=float(pr)) for p, c, b, n, pr in
                             q("SELECT product_id, category_id, brand_id, name, base_price FROM products")],
                "orders": [dict(oid=o, uid=u, ts=int(ts), total=float(t), status=s) for o, u, ts, t, s in
                           q(f"""SELECT order_id, user_id, UNIX_TIMESTAMP(placed_at),
                                        total_amount, status
                                 FROM orders WHERE status IN ({statuses})""", PURCHASE_STATUSES)],
            }
            lines = defaultdict(lambda: [0, 0.0])
            for o, p, qty, price in q(f"""SELECT oi.order_id, oi.product_id, oi.quantity, oi.unit_price
                                          FROM order_items oi JOIN orders o ON o.order_id = oi.order_id
                                          WHERE o.status IN ({statuses})""", PURCHASE_STATUSES):
                line = lines[(o, p)]          # one CONTAINS per (order, product), even if two variants
                line[0] += qty
                line[1] = float(price)
            data["contains"] = [dict(oid=o, pid=p, q=n, price=pr) for (o, p), (n, pr) in lines.items()]
            return data
    finally:
        conn.close()


def run_batches(session, cypher, rows):
    for i in range(0, len(rows), BATCH):
        session.execute_write(lambda tx, chunk: tx.run(cypher, rows=chunk).consume(), rows[i:i + BATCH])


def main():
    data = read_mysql()
    driver = neo4j_driver()
    try:
        with driver.session() as session:
            session.run("MATCH (n) CALL { WITH n DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS").consume()
            for stmt in CONSTRAINTS.read_text().split(";"):
                body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("//")).strip()
                if body:
                    session.run(body).consume()
            for name, cypher in LOAD.items():
                run_batches(session, cypher, data[name])
            counts = session.run("""MATCH (n) WITH labels(n)[0] AS label, count(*) AS n
                                    RETURN label, n ORDER BY label""").data()
    finally:
        driver.close()
    print("graph:", ", ".join(f"{c['label']}={c['n']}" for c in counts),
          f"| CONTAINS={len(data['contains'])}")


if __name__ == "__main__":
    main()
