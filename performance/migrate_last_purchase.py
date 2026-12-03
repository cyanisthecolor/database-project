"""One-off migration for a database loaded before users.last_order_at became last_purchase_at.

Usage:  python -m performance.migrate_last_purchase

Renames the column, replaces the order triggers with the ones in mysql/schema.sql (purchases only,
and status changes now update the user), and recomputes order_count / last_purchase_at from orders.
Safe to run twice. A fresh load (docker compose down -v, then the generators) does not need it.
"""
import re
from pathlib import Path

from generator.commerce import RECOMPUTE_USER_ORDER_STATS
from generator.db import mysql_conn

SCHEMA = Path(__file__).resolve().parent.parent / "mysql" / "schema.sql"


def trigger_statements():
    """CREATE TRIGGER statements from the DELIMITER // block of schema.sql (one source of truth)."""
    block = re.search(r"DELIMITER //\n(.*?)DELIMITER ;", SCHEMA.read_text(encoding="utf-8"), re.S).group(1)
    stmts = [s.strip() for s in block.split("//")]
    return [s[s.index("CREATE TRIGGER"):] for s in stmts if "CREATE TRIGGER" in s]


def main():
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT column_name FROM information_schema.columns
                           WHERE table_schema = DATABASE() AND table_name = 'users'
                             AND column_name IN ('last_order_at', 'last_purchase_at')""")
            cols = {r[0].lower() for r in cur.fetchall()}
            if "last_order_at" in cols:
                cur.execute("ALTER TABLE users RENAME COLUMN last_order_at TO last_purchase_at")
                print("renamed users.last_order_at -> last_purchase_at")
            for stmt in trigger_statements():
                name = re.search(r"CREATE TRIGGER (\w+)", stmt).group(1)
                cur.execute(f"DROP TRIGGER IF EXISTS {name}")
                cur.execute(stmt)
                print("created trigger", name)
            cur.execute(RECOMPUTE_USER_ORDER_STATS)
            print("recomputed order_count / last_purchase_at for", cur.rowcount, "changed users")
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
