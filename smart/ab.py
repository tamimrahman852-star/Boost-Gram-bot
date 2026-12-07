"""A/B testing for ads: two wordings share one budget. First both get a fair trial, then Thompson sampling moves most posts to
the wording with the better click-through while still testing the other one a little (no manual work, plain statistics)."""
import random


def pick_variant(stats: dict, min_posts: int = 3) -> str:
    """stats = {"a": (posts, views, clicks), "b": (posts, views, clicks)} from earlier placements of the campaign."""
    pa, va, ca = stats.get("a", (0, 0, 0))
    pb, vb, cb = stats.get("b", (0, 0, 0))
    if pa < min_posts or pb < min_posts:
        return "a" if pa <= pb else "b"                          # fair trial first
    sa = random.betavariate(1 + ca, 1 + max(0, va - ca))
    sb = random.betavariate(1 + cb, 1 + max(0, vb - cb))
    return "a" if sa >= sb else "b"


def summarize(rows) -> list:
    """Per-arm numbers for the advertiser from posted/completed placements."""
    agg = {}
    for p in rows:
        if p.status not in ("posted", "completed"):
            continue
        v = getattr(p, "variant", None) or "a"
        a = agg.setdefault(v, {"variant": v, "posts": 0, "views": 0, "clicks": 0})
        a["posts"] += 1
        a["views"] += p.views
        a["clicks"] += p.clicks
    out = []
    for v in sorted(agg):
        a = agg[v]
        a["ctr"] = round(a["clicks"] / a["views"] * 100, 2) if a["views"] else 0
        out.append(a)
    if len(out) == 2 and all(x["views"] >= 1000 for x in out):
        out[0 if out[0]["ctr"] >= out[1]["ctr"] else 1]["leading"] = True
    return out
