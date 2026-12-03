"""Step 5: login sessions -> Redis (session:{sha256(token)}, user:{user_id}:sessions).

Needs steps 3 and 4 (events in MongoDB). Run from the repo root:  python -m generator.sessions

A session stays in Redis for 30 days after it was last used (sliding TTL, redis/key_design.md),
so every user with events in the past 30 days has one session per device they used, built
from their latest browsing session on that device. The hash's session_id is the session_id on
that user's MongoDB events, so a session can be followed into the behaviour log.
Sarah's two sessions (tablet and laptop) come from shared/sarah_fixture.py.
"""
import hashlib
import random
import uuid
from datetime import timedelta

from shared.config import SARAH_USER_ID, SEED, SEED_OFFSETS, UTC, as_of_now, local_dt
from shared.sarah_fixture import SESSIONS as SARAH_SESSIONS
from generator.db import mongo_db, redis_client
from generator.events import sarah_events

SESSION_TTL = timedelta(days=30)


def recent_sessions(db, now):
    """Latest event session per (user, device) in the past 30 days, Sarah excluded."""
    pipeline = [
        {"$match": {"ts": {"$gte": now - SESSION_TTL, "$lt": now}, "user_id": {"$ne": SARAH_USER_ID}}},
        {"$group": {"_id": {"user_id": "$user_id", "session_id": "$session_id"},
                    "device": {"$first": "$device"}, "first": {"$min": "$ts"}, "last": {"$max": "$ts"}}},
    ]
    rows = [dict(user_id=r["_id"]["user_id"], session_id=r["_id"]["session_id"], device=r["device"],
                 first=utc(r["first"]), last=utc(r["last"]))
            for r in db.events.aggregate(pipeline, allowDiskUse=True)]
    return latest_per_device(rows)


def utc(dt):
    """pymongo returns naive datetimes that are already in UTC."""
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def latest_per_device(rows):
    best = {}
    for r in rows:
        key = (r["user_id"], r["device"])
        if key not in best or (r["last"], r["session_id"]) > (best[key]["last"], best[key]["session_id"]):
            best[key] = r
    return sorted(best.values(), key=lambda r: (r["user_id"], r["device"]))


def sarah_sessions():
    """Fixture sessions, linked to the session_id of Sarah's events on that device and day."""
    events = sarah_events()
    out = []
    for s in SARAH_SESSIONS:
        days_ago, hhmm = s["created"]
        sid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"sarah/{s['device']}/{days_ago}"))
        created = local_dt(days_ago, hhmm)
        last = max([e["ts"] for e in events if e["session_id"] == sid] + [created])
        out.append(dict(user_id=SARAH_USER_ID, session_id=sid, device=s["device"], first=created, last=last,
                        token=s["token"]))
    return out


def write_redis(sessions, now, r=None):
    r = r if r is not None else redis_client()
    for pattern in ("session:*", "user:*:sessions"):
        for key in r.scan_iter(pattern, count=2000):
            r.delete(key)
    rng = random.Random(SEED + SEED_OFFSETS["sessions"])
    pipe = r.pipeline(transaction=False)
    users = {}
    for n, s in enumerate(sessions, start=1):
        token = s.get("token") or f"{rng.getrandbits(256):064x}"     # handed to the client, never stored
        digest = hashlib.sha256(token.encode()).hexdigest()
        ttl = int((SESSION_TTL - (now - s["last"])).total_seconds())
        if ttl <= 0:
            continue
        pipe.hset(f"session:{digest}", mapping={
            "user_id": s["user_id"], "session_id": s["session_id"], "device": s["device"],
            "created_at": s["first"].isoformat(), "last_seen": s["last"].isoformat()})
        pipe.expire(f"session:{digest}", ttl)
        pipe.sadd(f"user:{s['user_id']}:sessions", digest)
        users[s["user_id"]] = max(users.get(s["user_id"], 0), ttl)
        if n % 2000 == 0:
            pipe.execute()
    for uid, ttl in users.items():
        pipe.expire(f"user:{uid}:sessions", ttl)
    pipe.execute()
    return len(users)


def main():
    now = as_of_now()
    sessions = sarah_sessions() + recent_sessions(mongo_db(), now)
    n_users = write_redis(sessions, now)
    print(f"sessions: {len(sessions)} for {n_users} users (Sarah: {len(SARAH_SESSIONS)})")


if __name__ == "__main__":
    main()
