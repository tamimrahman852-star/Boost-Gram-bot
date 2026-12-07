"""Cost per click and, when the ad points to one of the advertiser's tracked links with public numbers, an estimated cost per
new follower. The follower figure is an ESTIMATE: it is the growth during the campaign and also includes organic growth."""
from datetime import timezone
from decimal import Decimal
from urllib.parse import urlparse

from sqlalchemy import func, select

from config import PUBLIC_URL


async def roi(session, c, stats: dict) -> dict:
    out = {"cpc": stats.get("cpc"), "link": None}
    u = urlparse(c.button_url or "")
    if (u.hostname or "").lower() != (urlparse(PUBLIC_URL).hostname or "").lower() or not u.path.startswith("/go/"):
        return out
    from social.models import SocialLink, SocialLinkDay, SocialLinkSnapshot
    code = u.path[4:].strip("/")
    link = (await session.execute(select(SocialLink).where(SocialLink.code == code, SocialLink.user_id == c.advertiser_id))).scalar_one_or_none()
    if not link:
        return out
    start = (c.start_at if c.start_at.tzinfo else c.start_at.replace(tzinfo=timezone.utc)).date().isoformat()
    ad_clicks = int((await session.execute(select(func.coalesce(func.sum(SocialLinkDay.clicks), 0)).where(
        SocialLinkDay.link_id == link.id, SocialLinkDay.src == "ad", SocialLinkDay.day >= start))).scalar() or 0)
    info = {"name": link.name, "ad_clicks": ad_clicks, "gained": None, "cost_per_follower": None}
    if link.has_stats:
        rows = (await session.execute(select(SocialLinkSnapshot.day, SocialLinkSnapshot.followers).where(
            SocialLinkSnapshot.link_id == link.id).order_by(SocialLinkSnapshot.day))).all()
        before = [r for r in rows if r[0] <= start]
        base = before[-1] if before else (rows[0] if rows else None)
        if base and rows and rows[-1][0] > base[0]:
            gained = rows[-1][1] - base[1]
            info["gained"] = gained
            spent = Decimal(str(stats.get("spent") or 0))
            if gained > 0 and spent > 0:
                info["cost_per_follower"] = float(round(spent / gained, 2))
    out["link"] = info
    return out
