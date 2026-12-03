"""Usage: python -m performance.optimize [apply|drop|show]"""
import sys

from generator.db import mongo_db, mysql_conn, neo4j_driver

# (table, index name, columns, tasks)
MYSQL_INDEXES = [
    ("inventory", "ix_inventory_available", "(quantity_available)", "Q3"),
    ("carts", "ix_carts_status_updated", "(status, updated_at)", "Q7 (MySQL copy)"),
    ("carts", "ix_carts_created_status", "(created_at, status)", "Q11 (covering)"),
    ("orders", "ix_orders_user_status_placed", "(user_id, status, placed_at)", "Q13, Q10"),
]

FK_FALLBACK = {"ix_orders_user_status_placed": "CREATE INDEX fk_orders_user ON orders (user_id)"}

# (collection, keys, index name, tasks)
MONGO_INDEXES = [
    ("events", [("user_id", 1), ("type", 1), ("ts", -1)], "ix_events_user_type_ts", "Q2 (event log), Q6"),
    ("events", [("type", 1), ("product_id", 1)], "ix_events_type_product", "Q5"),
    ("products", [("category.path", 1), ("product_id", 1)], "ix_products_category_path", "Q1, Q4"),
]

# Q12: top-level category copied onto Product (graph denormalization)
NEO4J_APPLY = [
    "MATCH (p:Product)-[:IN_CATEGORY]->(:Category)-[:CHILD_OF]->(t:Category) SET p.top_category = t.slug",
    "CREATE INDEX product_top_category IF NOT EXISTS FOR (p:Product) ON (p.top_category)",
]
NEO4J_DROP = [
    "DROP INDEX product_top_category IF EXISTS",
    "MATCH (p:Product) REMOVE p.top_category",
]


def mysql_statements(action):
    if action == "apply":
        return [f"CREATE INDEX {name} ON {table} {cols}" for table, name, cols, _ in MYSQL_INDEXES]
    return [f"DROP INDEX {name} ON {table}" for table, name, _, _ in MYSQL_INDEXES]


def mysql(action):
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT table_name, index_name FROM information_schema.statistics "
                        "WHERE table_schema = DATABASE()")
            existing = {(t.lower(), i) for t, i in cur.fetchall()}
            for (table, name, _, _), sql in zip(MYSQL_INDEXES, mysql_statements(action)):
                present = (table, name) in existing
                if (action == "apply") != present:
                    if action == "drop" and name in FK_FALLBACK and (table, "fk_orders_user") not in existing:
                        cur.execute(FK_FALLBACK[name])
                        print("  MySQL  ", FK_FALLBACK[name])
                    cur.execute(sql)
                    print("  MySQL  ", sql)
            for table in {t for t, _, _, _ in MYSQL_INDEXES}:
                cur.execute(f"ANALYZE TABLE {table}")
                cur.fetchall()
        conn.commit()
    finally:
        conn.close()


def mongo(action):
    db = mongo_db()
    for coll, keys, name, _ in MONGO_INDEXES:
        present = name in db[coll].index_information()
        if action == "apply" and not present:
            db[coll].create_index(keys, name=name)
            print(f"  MongoDB  db.{coll}.createIndex({dict(keys)}, {{name: '{name}'}})")
        elif action == "drop" and present:
            db[coll].drop_index(name)
            print(f"  MongoDB  db.{coll}.dropIndex('{name}')")


def neo4j(action):
    driver = neo4j_driver()
    with driver.session() as s:
        for stmt in (NEO4J_APPLY if action == "apply" else NEO4J_DROP):
            s.run(stmt).consume()
            print("  Neo4j  ", stmt)
        if action == "apply":
            s.run("CALL db.awaitIndexes()").consume()
    driver.close()


def show():
    print("-- MySQL")
    for (table, name, cols, tasks), sql in zip(MYSQL_INDEXES, mysql_statements("apply")):
        print(f"{sql};  -- {tasks}")
    print("\n// MongoDB")
    for coll, keys, name, tasks in MONGO_INDEXES:
        print(f"db.{coll}.createIndex({dict(keys)}, {{ name: '{name}' }});  // {tasks}")
    print("\n// Neo4j (Q12)")
    for stmt in NEO4J_APPLY:
        print(stmt + ";")


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "show"
    if action == "show":
        return show()
    if action not in ("apply", "drop"):
        sys.exit("usage: python -m performance.optimize [apply|drop|show]")
    print(f"{action}:")
    mysql(action)
    mongo(action)
    neo4j(action)
    print("done")


if __name__ == "__main__":
    main()
