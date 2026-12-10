"""Best posting hours from real results on this platform (UTC). Only shown once there is enough data to mean something."""
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from database import AdPlacement, redis_client

MIN_POSTS, MIN_PER_HOUR, MIN_VIEWS_PER_HOUR = 40, 4, 1500


def compute(rows) -> dict:
    """rows = [(posted_at, views, clicks)]"""
    by = {}
    for at, v, c in rows:
        if not at or not v:
            continue
        h = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).hour
        a = by.setdefault(h, [0, 0, 0])
        a[0] += 1
        a[1] += v
        a[2] += c
    total = sum(a[0] for a in by.values())
    good = [(h, a) for h, a in by.items() if a[0] >= MIN_PER_HOUR and a[1] >= MIN_VIEWS_PER_HOUR]
    if total < MIN_POSTS or len(good) < 3:
        return {"enough": False, "posts": total}
    ranked = sorted(good, key=lambda x: x[1][2] / x[1][1], reverse=True)[:3]
    return {"enough": True, "posts": total, "hours": [{"hour_utc": h, "ctr": round(a[2] / a[1] * 100, 2), "posts": a[0]} for h, a in ranked]}


async def best_hours(session) -> dict:
    try:
        raw = await redis_client.get("bt:v1")
        if raw:
            return json.loads(raw)
    except Exception:
        pass
    since = datetime.now(timezone.utc) - timedelta(days=60)
    rows = (await session.execute(select(AdPlacement.posted_at, AdPlacement.views, AdPlacement.clicks).where(
        AdPlacement.status.in_(("posted", "completed")), AdPlacement.posted_at >= since).limit(30000))).all()
    out = compute(rows)
    try:
        await redis_client.set("bt:v1", json.dumps(out), ex=6 * 3600)
    except Exception:
        pass
    return out
