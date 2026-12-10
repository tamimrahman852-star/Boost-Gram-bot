"""Plain-language advice for a running campaign, from its own numbers. Never touches money or settings by itself."""
from datetime import datetime, timezone


def advise(c, stats: dict, now=None) -> list:
    now = now or datetime.now(timezone.utc)
    tips = []
    start = c.start_at if c.start_at.tzinfo else c.start_at.replace(tzinfo=timezone.utc)
    if c.status == "active" and (now - start).total_seconds() > 86400 and not stats.get("posts"):
        tips.append("no_delivery")                                       # live for a day, nothing posted: the bid is probably too low
    views, ctr = stats.get("views") or 0, stats.get("ctr") or 0
    if views >= 3000 and ctr < 0.3:
        tips.append("low_ctr")
    if views >= 2000 and not c.text_b:
        tips.append("try_ab")
    return tips
