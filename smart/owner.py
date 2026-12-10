"""Numbers for the bot owner (admin command /owner)."""
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from database import AdCampaign, AdChannel, AdPlacement, User, redis_client


async def snapshot(s) -> str:
    now = datetime.now(timezone.utc)
    d1, d7, d30 = now - timedelta(days=1), now - timedelta(days=7), now - timedelta(days=30)
    n = lambda q: s.scalar(q)     # noqa: E731
    users = await n(select(func.count(User.id)))
    new1 = await n(select(func.count(User.id)).where(User.created_at >= d1))
    new7 = await n(select(func.count(User.id)).where(User.created_at >= d7))
    act7 = await n(select(func.count(User.id)).where(User.last_active_at >= d7))
    blocked = await n(select(func.count(User.id)).where(User.smart_tips == False))     # noqa: E712
    camp_live = await n(select(func.count(AdCampaign.id)).where(AdCampaign.status == "active"))
    camp_pend = await n(select(func.count(AdCampaign.id)).where(AdCampaign.status == "pending_review"))
    chans = await n(select(func.count(AdChannel.id)).where(AdChannel.status == "active"))
    ok = ("posted", "completed")

    async def agg(since):
        r = (await s.execute(select(func.count(AdPlacement.id), func.coalesce(func.sum(AdPlacement.views), 0), func.coalesce(func.sum(AdPlacement.clicks), 0),
                                    func.coalesce(func.sum(AdPlacement.fee), 0)).where(AdPlacement.status.in_(ok), AdPlacement.posted_at >= since))).one()
        return int(r[0]), int(r[1]), int(r[2]), r[3]
    a1, a7, a30 = await agg(d1), await agg(d7), await agg(d30)
    try:
        from social.models import SocialAccount, SocialBio, SocialLink
        links = await n(select(func.count(SocialLink.id)))
        accs = await n(select(func.count(SocialAccount.id)))
        bios = await n(select(func.count(SocialBio.user_id)).where(SocialBio.enabled == 1))
    except Exception:
        links = accs = bios = "-"
    try:
        filt = await redis_client.get(f"fr:day:{now.date()}") or 0
        last = json.loads(await redis_client.get("smart:last") or "{}")
    except Exception:
        filt, last = 0, {}
    return (
        "📊 Owner dashboard\n\n"
        f"👥 Users: {users:,} · new 24h {new1:,} · new 7d {new7:,} · active 7d {act7:,} · tips off {blocked:,}\n\n"
        f"📣 Ads: {camp_live} live · {camp_pend} awaiting review · {chans} active channels\n"
        f"   24h: {a1[0]} posts · {a1[1]:,} views · {a1[2]:,} clicks · fee {a1[3]:,.0f}\n"
        f"   7d: {a7[0]} posts · {a7[1]:,} views · {a7[2]:,} clicks · fee {a7[3]:,.0f}\n"
        f"   30d: {a30[0]} posts · {a30[1]:,} views · {a30[2]:,} clicks · fee {a30[3]:,.0f}\n"
        f"🛡 Invalid clicks removed today: {filt}\n\n"
        f"🔗 Added links {links} · connected accounts {accs} · link-in-bio pages {bios}\n"
        f"💬 Last digest: {last or 'not run yet'}")
