"""Helpers shared by the query scripts: timing (median of 3 runs) and execution plans."""
import json
import statistics
import time


def timed(fn, runs=3):
    """Run fn() `runs` times; return (median milliseconds, result of the last run)."""
    times, result = [], None
    for _ in range(runs):
        start = time.perf_counter()
        result = fn()
        times.append((time.perf_counter() - start) * 1000)
    return statistics.median(times), result


def header(title, ms):
    print(f"\n=== {title}  (median of 3: {ms:.1f} ms)")


def show(rows, limit=10):
    for row in rows[:limit]:
        print("   ", json.dumps(row, default=str, ensure_ascii=False))
    if len(rows) > limit:
        print(f"    ... {len(rows) - limit} more rows")


def mysql_plan(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute("EXPLAIN ANALYZE " + sql, params)
        return "\n".join(r[0] for r in cur.fetchall())


def mongo_find_plan(db, coll, flt, projection=None, sort=None):
    cmd = {"find": coll, "filter": flt}
    if projection:
        cmd["projection"] = projection
    if sort:
        cmd["sort"] = sort
    return summarize(db.command("explain", cmd, verbosity="executionStats"))


def mongo_agg_plan(db, coll, pipeline):
    return summarize(db.command("explain", {"aggregate": coll, "pipeline": pipeline, "cursor": {}},
                                verbosity="executionStats"))


def summarize(plan):
    """Pull the winning plan stages and execution stats out of an explain() result."""
    def stages(p):
        out = []
        while isinstance(p, dict):
            out.append(p.get("stage", "?") + (f"({p['indexName']})" if "indexName" in p else ""))
            p = p.get("inputStage") or (p.get("inputStages") or [None])[0]
        return out

    if "stages" in plan:
        first = plan["stages"][0].get("$cursor", {})
        qp = first.get("queryPlanner", {})
        ex = first.get("executionStats", {})
        rest = [next(iter(s)) for s in plan["stages"][1:]]
    else:
        qp, ex, rest = plan.get("queryPlanner", {}), plan.get("executionStats", {}), []
    winning = qp.get("winningPlan", {})
    winning = winning.get("queryPlan", winning)
    return {"winning_plan": " <- ".join(stages(winning)), "later_stages": rest,
            "docs_examined": ex.get("totalDocsExamined"), "keys_examined": ex.get("totalKeysExamined"),
            "returned": ex.get("nReturned"), "time_ms": ex.get("executionTimeMillis")}
