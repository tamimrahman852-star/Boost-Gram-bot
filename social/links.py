"""Link mode: add a channel / page by pasting its public link. No login, no tokens.

  * YouTube links are resolved with the official YouTube Data API and a plain API key (public numbers only).
  * Facebook / Instagram / TikTok / Telegram / X links are stored as tracked links (their public numbers are not
    available without the owner's permission, so we do not pretend to read them).
  * Every link gets a tracked address  <PUBLIC_URL>/go/<code>  that counts visits and redirects to the real page.
"""
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from urllib.parse import parse_qs, unquote, urlparse

from sqlalchemy import delete, func, select, update

from config import PUBLIC_URL, logger
from database import AsyncSessionLocal
from social import providers, settings as S
from social.models import SocialLink, SocialLinkDay, SocialLinkSnapshot

_YT_HOSTS = ("youtube.com", "youtu.be")
_FB_HOSTS = ("facebook.com", "fb.com", "fb.me")
_IG_HOSTS = ("instagram.com",)
_CHANNEL_ID = re.compile(r"^UC[0-9A-Za-z_-]{22}$")
_SRC = re.compile(r"[^a-z0-9_-]")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _host_ok(host: str, allowed) -> bool:
    host = host.lower().removeprefix("www.").removeprefix("m.")
    return any(host == h or host.endswith("." + h) for h in allowed)


def tracked_url(code: str) -> str:
    return f"{PUBLIC_URL}/go/{code}"


# ------------------------------------------------------------------------------------------------ parsing
def parse_link(raw: str) -> dict:
    """-> {provider, url, name, username, yt:{kind,value}|None}. Raises ProviderError for anything we will not track."""
    raw = (raw or "").strip()
    if not raw or len(raw) > 400:
        raise providers.ProviderError("Paste the public link of your channel or page.")
    if raw.startswith("@") and re.fullmatch(r"@[\w.\-]{3,60}", raw):          # bare YouTube @handle
        raw = f"https://www.youtube.com/{raw}"
    if "://" not in raw:
        raw = "https://" + raw
    u = urlparse(raw)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise providers.ProviderError("That does not look like a valid link.")
    host = u.hostname.lower()
    if not _host_ok(host, S.LINK_HOSTS):
        raise providers.ProviderError("Only YouTube, Facebook, Instagram, TikTok, Telegram and X links are supported.")
    parts = [unquote(p) for p in u.path.split("/") if p]
    base = {"provider": "other", "name": host.removeprefix("www.").removeprefix("m."), "username": None, "yt": None}

    if _host_ok(host, _YT_HOSTS):
        yt = None
        if host.endswith("youtu.be") and parts:
            yt = ("video", parts[0])
        elif parts and parts[0].startswith("@"):
            yt = ("handle", parts[0])
        elif len(parts) >= 2 and parts[0] == "channel" and _CHANNEL_ID.match(parts[1]):
            yt = ("id", parts[1])
        elif len(parts) >= 2 and parts[0] == "user":
            yt = ("user", parts[1])
        elif len(parts) >= 2 and parts[0] == "c":
            yt = ("handle", "@" + parts[1])
        elif parts and parts[0] == "watch":
            v = (parse_qs(u.query).get("v") or [""])[0]
            yt = ("video", v) if v else None
        elif parts and parts[0] == "shorts" and len(parts) > 1:
            yt = ("video", parts[1])
        if not yt:
            raise providers.ProviderError("Paste a YouTube channel link, for example youtube.com/@yourchannel")
        return {**base, "provider": "youtube", "yt": {"kind": yt[0], "value": yt[1]}, "name": "YouTube",
                "url": f"https://www.youtube.com/{yt[1]}" if yt[0] == "handle" else raw.split("#")[0][:500]}

    if _host_ok(host, _FB_HOSTS) or _host_ok(host, _IG_HOSTS):
        if not parts:
            raise providers.ProviderError("Paste the link of your page or profile, not the home page.")
        prov = "instagram" if _host_ok(host, _IG_HOSTS) else "facebook"
        handle = parts[0] if parts[0] not in ("profile.php", "pages", "p", "people") else (parts[1] if len(parts) > 1 else parts[0])
        clean = f"https://{'www.instagram.com' if prov == 'instagram' else 'www.facebook.com'}/" + "/".join(parts[:2] if parts[0] in ("pages", "people") else parts[:1])
        if parts[0] == "profile.php":
            clean += "?id=" + (parse_qs(u.query).get("id") or [""])[0][:30]
        return {**base, "provider": prov, "url": clean[:500], "name": handle[:80], "username": "@" + handle[:60]}

    # TikTok / Telegram / X
    clean = f"https://{host}/" + "/".join(parts[:2]) if parts else f"https://{host}/"
    return {**base, "url": clean[:500], "name": (parts[0] if parts else host)[:80], "username": ("@" + parts[0].lstrip("@")) if parts else None}


# ------------------------------------------------------------------------------------------------ public YouTube numbers
async def youtube_public(kind: str, value: str) -> Optional[dict]:
    """Public channel numbers through the official API (API key only). None when no key is configured."""
    if not S.YOUTUBE_API_KEY:
        return None
    key = {"key": S.YOUTUBE_API_KEY, "part": "snippet,statistics"}
    if kind == "video":
        v = await providers._req("GET", f"{providers.YT}/videos", params={"key": S.YOUTUBE_API_KEY, "part": "snippet", "id": value})
        items = v.get("items") or []
        if not items:
            raise providers.ProviderError("That video was not found.")
        key["id"] = items[0]["snippet"]["channelId"]
    elif kind == "id":
        key["id"] = value
    elif kind == "handle":
        key["forHandle"] = value
    else:
        key["forUsername"] = value
    js = await providers._req("GET", f"{providers.YT}/channels", params=key)
    items = js.get("items") or []
    if not items:
        raise providers.ProviderError("Channel not found. Check the link and try again.")
    c = items[0]
    st, sn = c.get("statistics") or {}, c.get("snippet") or {}
    return {"external_id": c["id"], "name": (sn.get("title") or "YouTube")[:255], "username": sn.get("customUrl"),
            "followers": 0 if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount") or 0),
            "views": int(st.get("viewCount") or 0), "posts": int(st.get("videoCount") or 0)}


# ------------------------------------------------------------------------------------------------ add / list / delete
async def add_link(session, uid: int, raw: str) -> SocialLink:
    info = parse_link(raw)
    have = (await session.execute(select(func.count(SocialLink.id)).where(SocialLink.user_id == uid))).scalar() or 0
    if have >= S.MAX_LINKS_PER_USER:
        raise providers.ProviderError("You reached the limit of added links. Remove one first.")
    pub = None
    if info["provider"] == "youtube":
        pub = await youtube_public(info["yt"]["kind"], info["yt"]["value"])
        if pub:
            info["url"] = f"https://www.youtube.com/channel/{pub['external_id']}"        # one canonical url per channel
            info["name"], info["username"] = pub["name"], pub["username"]
    dup = (await session.execute(select(SocialLink).where(SocialLink.user_id == uid, SocialLink.url == info["url"]))).scalar_one_or_none()
    if dup:
        return dup
    link = SocialLink(user_id=uid, code=secrets.token_urlsafe(6).replace("-", "a").replace("_", "b")[:8], provider=info["provider"],
                      url=info["url"], name=info["name"][:255], username=info["username"], has_stats=1 if pub else 0,
                      external_id=pub["external_id"] if pub else None, base_followers=pub["followers"] if pub else None)
    session.add(link)
    await session.flush()
    if pub:
        session.add(SocialLinkSnapshot(link_id=link.id, day=date.today().isoformat(), followers=pub["followers"],
                                       views=pub["views"], posts=pub["posts"]))
        link.last_sync_at = _now()
    await session.commit()
    return link


async def remove_link(session, link: SocialLink) -> None:
    await session.execute(delete(SocialLinkDay).where(SocialLinkDay.link_id == link.id))
    await session.execute(delete(SocialLinkSnapshot).where(SocialLinkSnapshot.link_id == link.id))
    await session.delete(link)
    await session.commit()


async def sync_link(session, link: SocialLink) -> bool:
    if not link.has_stats or not link.external_id:
        return False
    try:
        pub = await youtube_public("id", link.external_id)
    except providers.ProviderError as e:
        link.last_error = str(e)[:200]
        await session.commit()
        return False
    if not pub:
        return False
    day = date.today().isoformat()
    snap = (await session.execute(select(SocialLinkSnapshot).where(SocialLinkSnapshot.link_id == link.id, SocialLinkSnapshot.day == day))).scalar_one_or_none()
    if snap is None:
        snap = SocialLinkSnapshot(link_id=link.id, day=day)
        session.add(snap)
    snap.followers, snap.views, snap.posts = pub["followers"], pub["views"], pub["posts"]
    link.name, link.username = pub["name"], pub["username"] or link.username
    if link.base_followers is None:
        link.base_followers = pub["followers"]
    link.last_sync_at, link.last_error = _now(), None
    await session.commit()
    return True


async def sync_links_due() -> int:
    """Worker: one public snapshot per link per day."""
    import asyncio
    limit = _now() - timedelta(hours=S.MIN_SYNC_AGE_HOURS)
    async with AsyncSessionLocal() as s:
        ids = [r[0] for r in (await s.execute(select(SocialLink.id).where(
            SocialLink.has_stats == 1, (SocialLink.last_sync_at == None) | (SocialLink.last_sync_at < limit)  # noqa: E711
        ).limit(500))).all()]
    done = 0
    for lid in ids:
        try:
            async with AsyncSessionLocal() as s:
                link = (await s.execute(select(SocialLink).where(SocialLink.id == lid))).scalar_one_or_none()
                if link and await sync_link(s, link):
                    done += 1
        except Exception as e:
            logger.warning(f"link sync failed for {lid}: {type(e).__name__}")
        await asyncio.sleep(0.5)
    return done


# ------------------------------------------------------------------------------------------------ click tracking
async def record_click(code: str, src: str, first_today: bool) -> Optional[str]:
    """Count one visit. `first_today` = first time this visitor came today (a unique). Returns the redirect target or None."""
    src = _SRC.sub("", (src or "").lower())[:24]
    day = date.today().isoformat()
    async with AsyncSessionLocal() as s:
        link = (await s.execute(select(SocialLink).where(SocialLink.code == code))).scalar_one_or_none()
        if not link:
            return None
        row = (await s.execute(select(SocialLinkDay).where(
            SocialLinkDay.link_id == link.id, SocialLinkDay.day == day, SocialLinkDay.src == src))).scalar_one_or_none()
        if row is None:
            row = SocialLinkDay(link_id=link.id, day=day, src=src, clicks=0, uniques=0)
            s.add(row)
            await s.flush()
        row.clicks += 1
        row.uniques += 1 if first_today else 0
        link.clicks_total += 1
        await s.commit()
        return link.url


# ------------------------------------------------------------------------------------------------ analytics
def ad_buttons(l: SocialLink) -> list:
    """Ready-made ad buttons for this link. Every one goes through the tracked address, so each ad click shows up in the
    link's analytics under the source "ad" and the growth since the ad started can be compared with the clicks it brought."""
    base = tracked_url(l.code)
    is_chan = l.provider == "youtube" and "/channel/" in (l.url or "")
    if l.provider == "youtube":
        out = [{"goal": "watch", "text": "▶️ Watch now", "url": f"{base}?s=ad"}] if not is_chan else [
            {"goal": "subscribe", "text": "🔔 Subscribe", "url": f"{base}?s=ad&g=sub"},
            {"goal": "visit", "text": "▶️ Watch videos", "url": f"{base}?s=ad"}]
    elif l.provider == "facebook":
        out = [{"goal": "follow", "text": "👍 Follow page", "url": f"{base}?s=ad"}]
    elif l.provider == "instagram":
        out = [{"goal": "follow", "text": "📸 Follow", "url": f"{base}?s=ad"}]
    else:
        out = [{"goal": "visit", "text": "🔗 Open", "url": f"{base}?s=ad"}]
    return out


def _tag(l: SocialLink) -> dict:
    return {"ad_buttons": ad_buttons(l), "id": l.id, "provider": l.provider, "name": l.name, "username": l.username, "url": l.url,
            "tracked_url": tracked_url(l.code), "has_stats": bool(l.has_stats), "clicks": l.clicks_total,
            "added": l.created_at.date().isoformat() if l.created_at else None}


async def summary(session, l: SocialLink) -> dict:
    last = (await session.execute(select(SocialLinkSnapshot).where(SocialLinkSnapshot.link_id == l.id)
                                  .order_by(SocialLinkSnapshot.day.desc()).limit(1))).scalar_one_or_none()
    out = _tag(l)
    out["followers"] = last.followers if last else None
    out["gained"] = (last.followers - l.base_followers) if last and l.base_followers is not None else None
    return out


async def analytics(session, l: SocialLink, days: int = 30) -> dict:
    since = (date.today() - timedelta(days=days - 1)).isoformat()
    snaps = (await session.execute(select(SocialLinkSnapshot).where(
        SocialLinkSnapshot.link_id == l.id, SocialLinkSnapshot.day >= since).order_by(SocialLinkSnapshot.day))).scalars().all()
    rows = (await session.execute(select(SocialLinkDay).where(SocialLinkDay.link_id == l.id, SocialLinkDay.day >= since))).scalars().all()
    by_day, by_src = {}, {}
    for r in rows:
        d = by_day.setdefault(r.day, {"c": 0, "u": 0})
        d["c"] += r.clicks
        d["u"] += r.uniques
        if r.src:
            by_src[r.src] = by_src.get(r.src, 0) + r.clicks
    clicks = [{"d": (date.today() - timedelta(days=days - 1 - i)).isoformat()} for i in range(days)]
    for x in clicks:
        v = by_day.get(x["d"], {"c": 0, "u": 0})
        x["c"], x["u"] = v["c"], v["u"]
    series = [{"d": s.day, "f": s.followers} for s in snaps]
    total_c, total_u = sum(x["c"] for x in clicks), sum(x["u"] for x in clicks)
    gained = (series[-1]["f"] - l.base_followers) if series and l.base_followers is not None else None
    insights = []
    if l.has_stats:
        if len(series) < 2:
            insights.append({"k": "collecting"})
        elif gained is not None:
            insights.append({"k": "since_added", "gained": gained, "clicks": l.clicks_total})
            if l.clicks_total >= 20 and gained > 0:
                insights.append({"k": "per_click", "pct": round(gained * 100 / l.clicks_total, 1)})
    else:
        insights.append({"k": "no_public_stats"})
    if total_c == 0:
        insights.append({"k": "no_clicks"})
    return {"link": await summary(session, l), "followers": series, "clicks": clicks, "clicks_total_window": total_c,
            "uniques_window": total_u, "sources": sorted(({"s": k, "c": v} for k, v in by_src.items()), key=lambda x: -x["c"])[:8],
            "insights": insights}
