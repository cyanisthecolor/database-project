"""Usage: python -m performance.compare  ->  performance/comparison.md"""
import json
from pathlib import Path

OUT = Path(__file__).parent
BASE = {"Q12-opt": "Q12", "Q13-denorm": "Q13"}   # rewritten query -> original task


def plan_summary(plan):
    if plan is None:
        return "key lookups (no plan)"
    if isinstance(plan, dict) and "error" in plan:
        return "plan unavailable"
    if isinstance(plan, dict) and "db_hits" in plan:
        return f"{plan['db_hits']:,} db hits"
    if isinstance(plan, dict):
        return f"{plan.get('winning_plan')}; docs examined {plan.get('docs_examined')}, keys {plan.get('keys_examined')}"
    lines = [l.strip() for l in plan.splitlines()]
    scans = [l.split("(")[0].strip("-> ").strip() for l in lines
             if l.startswith("-> Table scan") or "Index range scan" in l or "Covering index" in l
             or "Index lookup" in l or "Index scan" in l]
    return "; ".join(dict.fromkeys(scans)) or lines[0][:80]


def main():
    before = json.loads((OUT / "timings_before.json").read_text(encoding="utf-8"))
    after = json.loads((OUT / "timings_after.json").read_text(encoding="utf-8"))
    rows = ["| Task | Store | Before (ms) | After (ms) | Speed-up | Same answer | Plan before | Plan after |",
            "|---|---|---:|---:|---:|:---:|---|---|"]
    for tid in after:
        a = after[tid]
        b = before.get(BASE.get(tid, tid))
        name = f"{tid} (vs {BASE[tid]})" if tid in BASE else tid
        if b is None:
            rows.append(f"| {name} | {a['store']} | – | {a['median_ms']} | – | – | – | {plan_summary(a['plan'])} |")
            continue
        speed = b["median_ms"] / a["median_ms"] if a["median_ms"] else float("inf")
        same = "yes" if a["answer_sha1"] == b["answer_sha1"] else "NO"
        rows.append(f"| {name} | {a['store']} | {b['median_ms']} | {a['median_ms']} | {speed:.1f}x | {same} | "
                    f"{plan_summary(b['plan'])} | {plan_summary(a['plan'])} |")
    over = [t for t, v in before.items() if v["median_ms"] > 2000]
    note = (f"\nTasks over 2 s before optimization: {', '.join(over)}\n" if over
            else "\nEvery task finished under 2 s before optimization.\n")
    text = "\n".join(rows) + "\n" + note
    (OUT / "comparison.md").write_text(text, encoding="utf-8")
    print(text)
    print(f"saved {OUT / 'comparison.md'}")


if __name__ == "__main__":
    main()
