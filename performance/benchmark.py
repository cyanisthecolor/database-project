"""Usage: python -m performance.benchmark <label>  ->  performance/timings_<label>.json"""
import hashlib
import json
import sys
from datetime import timedelta
from pathlib import Path

from shared.config import SARAH_USER_ID, as_of_now
from generator.db import mongo_db, mysql_conn, neo4j_driver, redis_client
from queries import q1_q6 as A
from queries import q7_q13 as B
from queries.common import mongo_agg_plan, mongo_find_plan, timed

OUT = Path(__file__).parent

Q13_DENORM_SQL = """
SELECT user_id,
       CONCAT(first_name, ' ', last_name)  AS name,
       order_count                         AS total_orders,
       last_purchase_at                    AS last_purchase_at,
       DATEDIFF(%s, last_purchase_at)      AS days_since_last_purchase
FROM users
ORDER BY user_id
"""

Q12_OPT_CYPHER = """
MATCH (:Product {top_category: 'headphones'})<-[:CONTAINS]-(o:Order)
WITH DISTINCT o
MATCH (o)-[:CONTAINS]->(p:Product)
WHERE p.top_category <> 'headphones'
RETURN p.product_id AS product_id, p.name AS name, p.top_category AS category,
       count(o) AS orders_with_headphones
ORDER BY orders_with_headphones DESC, product_id
LIMIT 3
"""


def mysql_plan(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute("EXPLAIN ANALYZE " + sql, params)
        return "\n".join(r[0] for r in cur.fetchall())


def neo4j_profile(driver, cypher):
    def total(op):
        return op.get("dbHits", 0) + sum(total(c) for c in op.get("children", []))

    def ops(op):
        return [op.get("operatorType", "?").split("@")[0]] + [o for c in op.get("children", []) for o in ops(c)]

    with driver.session() as s:
        plan = s.run("PROFILE " + cypher).consume().profile
    return {"db_hits": total(plan), "operators": " <- ".join(ops(plan))}


def neo4j_run(driver, cypher):
    with driver.session() as s:
        return s.run(cypher).data()


def has_top_category(driver):
    with driver.session() as s:
        return s.run("MATCH (p:Product) WHERE p.top_category IS NOT NULL RETURN count(p) AS n").single()["n"] > 0


def tasks(db, r, conn, driver, now):
    now_utc = B.utc_naive(now)
    q11 = (B.utc_naive(now - B.THIRTY_DAYS), now_utc)
    q2_pipe, q6_pipe = A.q2_pipeline(now), A.q6_pipeline(now, A.sarah_timezone(conn))
    out = [
        ("Q1", "fashion products + attributes", "MongoDB", lambda: A.q1(db),
         lambda: mongo_find_plan(db, "products", A.Q1_FILTER, A.Q1_PROJECTION, {"product_id": 1})),
        ("Q2", "Sarah's last 5 views (Redis + names from MongoDB)", "Redis + MongoDB",
         lambda: A.q2_redis(db, r, now), None),
        ("Q2-log", "Q2 from the MongoDB event log", "MongoDB", lambda: A.q2_mongo(db, now),
         lambda: mongo_agg_plan(db, "events", q2_pipe)),
        ("Q3", "variants with < 5 available", "MySQL", lambda: A.q3(conn),
         lambda: mysql_plan(conn, A.Q3_SQL)),
        ("Q4", "fashion blue or L, in stock", "MongoDB + Redis", lambda: A.q4(db, r),
         lambda: mongo_agg_plan(db, "products", A.Q4_PIPELINE)),
        ("Q5", "views per product page (aggregation)", "MongoDB", lambda: A.q5_mongo(db),
         lambda: mongo_agg_plan(db, "events", A.Q5_PIPELINE)),
        ("Q5-redis", "views per product page (product:views)", "Redis + MongoDB", lambda: A.q5_redis(db, r), None),
        ("Q6", "Sarah's searches by term and time of day", "MySQL + MongoDB", lambda: A.q6(db, conn, now),
         lambda: mongo_agg_plan(db, "events", q6_pipe)),
        ("Q7", "active carts (live carts)", "Redis", lambda: B.q7_redis(r), None),
        ("Q7-mysql", "active carts (durable copy)", "MySQL", lambda: B.rows(conn, B.Q7_SQL),
         lambda: mysql_plan(conn, B.Q7_SQL)),
        ("Q8", "Sarah's orders", "MySQL", lambda: B.q8(conn),
         lambda: mysql_plan(conn, B.Q8_SQL, (SARAH_USER_ID,))),
        ("Q9", "Sarah's returns", "MySQL", lambda: B.rows(conn, B.Q9_SQL, (SARAH_USER_ID,)),
         lambda: mysql_plan(conn, B.Q9_SQL, (SARAH_USER_ID,))),
        ("Q10", "avg days between Sarah's purchases", "MySQL", lambda: B.rows(conn, B.Q10_SQL, (SARAH_USER_ID,)),
         lambda: mysql_plan(conn, B.Q10_SQL, (SARAH_USER_ID,))),
        ("Q11", "% carts in past 30 days never converted", "MySQL", lambda: B.rows(conn, B.Q11_SQL, q11),
         lambda: mysql_plan(conn, B.Q11_SQL, q11)),
        ("Q12", "top 3 bought with headphones", "Neo4j", lambda: neo4j_run(driver, B.Q12_CYPHER),
         lambda: neo4j_profile(driver, B.Q12_CYPHER)),
        ("Q12-mysql", "Q12 as SQL", "MySQL", lambda: B.rows(conn, B.Q12_SQL),
         lambda: mysql_plan(conn, B.Q12_SQL)),
        ("Q13", "days since last purchase + order count per user", "MySQL",
         lambda: B.rows(conn, B.Q13_SQL, (now_utc,)), lambda: mysql_plan(conn, B.Q13_SQL, (now_utc,))),
        ("Q13-denorm", "Q13 from users.order_count / last_purchase_at", "MySQL",
         lambda: B.rows(conn, Q13_DENORM_SQL, (now_utc,)), lambda: mysql_plan(conn, Q13_DENORM_SQL, (now_utc,))),
    ]
    if has_top_category(driver):
        out.append(("Q12-opt", "Q12 using Product.top_category", "Neo4j",
                    lambda: neo4j_run(driver, Q12_OPT_CYPHER), lambda: neo4j_profile(driver, Q12_OPT_CYPHER)))
    return out


def size(result):
    if isinstance(result, tuple):
        result = result[-1] if isinstance(result[-1], (list, dict)) else result[0]
    return len(result) if isinstance(result, (list, dict)) else 1


def fingerprint(result):
    return hashlib.sha1(json.dumps(result, default=str, sort_keys=True).encode()).hexdigest()[:12]


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    db, r, conn, driver = mongo_db(), redis_client(), mysql_conn(), neo4j_driver()
    now = as_of_now()
    results = {}
    print(f"{'task':<11}{'store':<17}{'median ms':>10}  rows")
    for tid, desc, store, run, plan in tasks(db, r, conn, driver, now):
        ms, res = timed(run)
        try:
            plan_info = plan() if plan else None
        except Exception as e:
            plan_info = {"error": str(e)}
        results[tid] = {"description": desc, "store": store, "median_ms": round(ms, 1),
                        "rows": size(res), "plan": plan_info,
                        "answer_sha1": fingerprint(res)}
        print(f"{tid:<11}{store:<17}{ms:>10.1f}  {size(res)}")
    conn.close()
    driver.close()
    path = OUT / f"timings_{label}.json"
    path.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    print(f"saved {path}")


if __name__ == "__main__":
    main()
