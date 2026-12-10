"""Publisher quality score (0-100) from real delivery data: how much of the audience actually sees posts, whether the click rate looks
natural (too low = ignored, absurdly high = suspicious), and reliability (strikes, failed posts). Returned with plain reason keys."""
from decimal import Decimal

from config import AdRules


def score(members: int, strikes: int, rows) -> dict:
    done = [p for p in rows if p.status in ("posted", "completed")]
    failed = sum(1 for p in rows if p.status == "failed")
    if len(done) < 3 or members <= 0:
        return {"score": None, "posts": len(done), "flags": []}
    views = sum(p.views for p in done)
    clicks = sum(p.clicks for p in done)
    reach = (views / len(done)) / members
    ctr = clicks / views if views else 0.0
    base = float(AdRules.DEFAULT_CTR)
    reach_s = min(1.0, reach / 0.15)                                     # 15% of members seeing a post is healthy
    if ctr > 0.15:
        ctr_s = 0.2                                                      # clicks far above normal: suspicious
    else:
        ctr_s = min(1.0, ctr / max(base * 0.5, 0.001))
    rel_s = max(0.0, 1.0 - strikes * 0.25 - (failed / max(1, len(rows))))
    total = round(100 * (0.45 * reach_s + 0.30 * ctr_s + 0.25 * rel_s))
    if ctr > 0.15:
        total = min(total, 40)                                           # absurd click rate: never score as healthy
    flags = []
    if reach < 0.05:
        flags.append("low_reach")
    if ctr > 0.15:
        flags.append("odd_ctr")
    elif ctr < base * 0.25:
        flags.append("low_ctr")
    if strikes:
        flags.append("strikes")
    return {"score": total, "posts": len(done), "reach": round(reach * 100, 1), "ctr": round(ctr * 100, 2), "flags": flags}
