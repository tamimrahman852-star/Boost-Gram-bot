"""Campaign analytics for advertisers, computed ONLY from the aggregated counters we already keep per post (views, clicks, spend).
No personal data is involved: nothing here identifies who viewed or clicked (visitors are only ever counted through a one-way hash)."""
import csv
import io
from decimal import Decimal

_DONE = ("posted", "completed")


def _f(v) -> float:
    return float(v) if v is not None else 0.0


def by_channel(rows, chans) -> list:
    agg = {}
    for p in rows:
        if p.status not in _DONE:
            continue
        a = agg.setdefault(p.channel_id, {"posts": 0, "views": 0, "clicks": 0, "spent": Decimal(0)})
        a["posts"] += 1
        a["views"] += p.views
        a["clicks"] += p.clicks
        a["spent"] += Decimal(p.price) + Decimal(p.fee)
    out = []
    for cid, a in agg.items():
        ch = chans.get(cid)
        v, k, sp = a["views"], a["clicks"], a["spent"]
        out.append({"title": (ch.title if ch else "—"), "posts": a["posts"], "views": v, "clicks": k, "ctr": round(k / v * 100, 2) if v else 0.0, "spent": _f(sp),
                    "cpc": round(_f(sp) / k, 2) if k else None, "cpm": round(_f(sp) / v * 1000, 2) if v else None, "cpv": round(_f(sp) / v, 4) if v else None})
    return sorted(out, key=lambda x: -x["spent"])[:20]


def by_hour(rows) -> list:
    """Performance by the hour (UTC) the post went live: which posting times really work for THIS campaign."""
    agg = {}
    for p in rows:
        if p.status not in _DONE or not p.posted_at:
            continue
        h = p.posted_at.hour
        a = agg.setdefault(h, {"posts": 0, "views": 0, "clicks": 0})
        a["posts"] += 1
        a["views"] += p.views
        a["clicks"] += p.clicks
    return [{"hour": h, **a, "ctr": round(a["clicks"] / a["views"] * 100, 2) if a["views"] else 0.0} for h, a in sorted(agg.items())]


def _cell(v):
    """Spreadsheet-safe text: a channel title like '=HYPERLINK(...)' must not run as a formula when the CSV is opened."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def csv_report(c, stats: dict, rows, chans) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Campaign", _cell(c.title)])
    w.writerow(["Pricing model", c.pricing.upper(), "Bid (GRAM)", _f(c.bid)])
    w.writerow(["Budget", _f(c.budget), "Spent", _f(c.spent), "Remaining", _f(c.budget - c.spent - c.refunded)])
    w.writerow(["Views", stats.get("views"), "Clicks", stats.get("clicks"), "CTR %", stats.get("ctr"), "Bot starts", stats.get("bot_starts")])
    w.writerow(["Cost per click", stats.get("cpc"), "Cost per 1,000 views", stats.get("cpm"), "Cost per view", stats.get("cpv"), "Cost per bot start", stats.get("cps")])
    w.writerow([])
    w.writerow(["Date (UTC)", "Channel", "Variant", "Status", "Views", "Clicks", "CTR %", "Spent (GRAM)"])
    for p in sorted(rows, key=lambda r: r.created_at):
        ch = chans.get(p.channel_id)
        w.writerow([(p.posted_at or p.created_at).strftime("%Y-%m-%d %H:%M"), _cell(ch.title if ch else ""), getattr(p, "variant", None) or "a", p.status, p.views, p.clicks,
                    round(p.clicks / p.views * 100, 2) if p.views else 0, _f(Decimal(p.price) + Decimal(p.fee))])
    return out.getvalue()
