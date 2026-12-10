"""Useful, truthful nudges. A user only gets a message when OUR data gives a real reason (ad budget nearly spent, weekly growth,
a streak about to end, a welcome tip, unclaimed balance). At most one smart message per user per day, never to anyone who
blocked the bot or switched tips off, and every message has a one-tap "stop tips" button. Nothing here invents activity."""
import asyncio
import html
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from sqlalchemy import func, select

from config import WEBAPP_URL, logger
from database import AdCampaign, AsyncSessionLocal, User, redis_client
from smart import gemini, settings as S

_PH = re.compile(r"\{(\w+)\}")

KINDS = {
    "budget_low": dict(allowed=("title", "pct"), tab="ads", cool=2,
        brief="Tell an advertiser that one of their ad campaigns has little budget left and they can top it up so it keeps running.",
        en="💡 Your ad “{title}” has only {pct}% of its budget left. Top it up to keep it running.",
        bn="💡 আপনার বিজ্ঞাপন “{title}”-এর বাজেটের মাত্র {pct}% বাকি। চালু রাখতে বাজেট বাড়িয়ে নিন।"),
    "growth_report": dict(allowed=("name", "gained", "clicks"), tab="social", cool=6,
        brief="Share a weekly growth report: how many followers a channel gained in the last 7 days and how many link clicks it got.",
        en="📈 Weekly report for {name}: {gained} followers in 7 days and {clicks} tracked clicks. Open the app for details.",
        bn="📈 {name}-এর সাপ্তাহিক রিপোর্ট: ৭ দিনে {gained} ফলোয়ার ও {clicks}টি ট্র্যাক করা ক্লিক। বিস্তারিত অ্যাপে দেখুন।"),
    "growth_stalled": dict(allowed=("name",), tab="social", cool=6,
        brief="Gently tell a creator that their channel did not grow in the last 7 days and suggest trying a fresh ad or a new video.",
        en="📊 {name} did not grow in the last 7 days. A fresh video or a small ad test can help. Want to try?",
        bn="📊 গত ৭ দিনে {name}-এর গ্রোথ হয়নি। নতুন ভিডিও বা ছোট একটি বিজ্ঞাপন টেস্ট কাজে দিতে পারে। চেষ্টা করবেন?"),
    "ad_lowctr": dict(allowed=("title", "ctr"), tab="ads", cool=3,
        brief="Tell an advertiser that one of their ads gets few clicks and suggest testing a second wording or a clearer button.",
        en="📉 Your ad “{title}” has a {ctr}% click rate. Try a second wording (A/B test) or a clearer button.",
        bn="📉 আপনার বিজ্ঞাপন “{title}”-এর ক্লিক রেট {ctr}%। দ্বিতীয় লেখা (A/B টেস্ট) বা আরও স্পষ্ট বাটন চেষ্টা করুন।"),
    "ad_nodelivery": dict(allowed=("title",), tab="ads", cool=3,
        brief="Tell an advertiser that their ad has not been posted yet and that a higher bid helps it get chosen.",
        en="⏳ Your ad “{title}” has not been posted yet. A higher bid helps it get picked.",
        bn="⏳ আপনার বিজ্ঞাপন “{title}” এখনো পোস্ট হয়নি। বিড বাড়ালে এটি বাছাই হওয়ার সম্ভাবনা বাড়ে।"),
    "welcome0": dict(allowed=("name",), tab="social", cool=30,
        brief="Welcome a new user and explain they can paste their YouTube, Facebook or Instagram link under Profile > Connected accounts to track clicks and growth.",
        en="👋 Welcome {name}! Paste your YouTube, Facebook or Instagram link in Profile → Connected accounts to track clicks and growth.",
        bn="👋 স্বাগতম {name}! ক্লিক ও গ্রোথ ট্র্যাক করতে প্রোফাইল → কানেক্টেড অ্যাকাউন্টে আপনার YouTube, Facebook বা Instagram লিংক দিন।"),
    "welcome1": dict(allowed=("name",), tab="ads", cool=30,
        brief="Tell a new user that they can promote their channel or page with a Subscribe or Follow button ad inside the app.",
        en="🚀 {name}, you can promote your channel or page with a Subscribe or Follow button ad. Create one in the Ads tab.",
        bn="🚀 {name}, Subscribe বা Follow বাটনসহ বিজ্ঞাপন দিয়ে আপনার চ্যানেল বা পেজ প্রমোট করতে পারেন। Ads ট্যাবে বানিয়ে নিন।"),
    "welcome2": dict(allowed=("name",), tab="", cool=30,
        brief="Tell a new user to come back daily to keep a streak and claim the daily bonus.",
        en="🔥 {name}, come back daily to keep your streak and claim the daily bonus.",
        bn="🔥 {name}, স্ট্রিক ধরে রাখতে ও ডেইলি বোনাস নিতে প্রতিদিন ঘুরে যান।"),
    "comeback": dict(allowed=("balance",), tab="", cool=7,
        brief="Remind a returning user that they have a GRAM balance waiting and new tasks and tools are available in the app.",
        en="👋 You have {balance} GRAM in your balance. Open the app to see what you can do with it.",
        bn="👋 আপনার ব্যালেন্সে {balance} GRAM আছে। কী করা যায় দেখতে অ্যাপ খুলুন।"),
    "streak": dict(allowed=("streak",), tab="", cool=1,
        brief="Remind a user that their daily streak will end today unless they claim the daily bonus.",
        en="🔥 Your {streak}-day streak ends today unless you claim your daily bonus.",
        bn="🔥 আজ ডেইলি বোনাস না নিলে আপনার {streak} দিনের স্ট্রিক শেষ হয়ে যাবে।"),
}


def _fmt(template: str, vals: dict) -> str:
    return _PH.sub(lambda m: html.escape(str(vals.get(m.group(1), "")), quote=False), html.escape(template, quote=False))


async def render(kind: str, lang: str, vals: dict) -> str:
    k = KINDS[kind]
    tpl = await gemini.template(kind, lang, k["brief"], k["allowed"]) if lang not in ("en",) else None
    if not tpl:
        tpl = k["bn"] if lang == "bn" else k["en"]
    return _fmt(tpl, vals)


def _kb(tab: str) -> InlineKeyboardMarkup:
    rows = []
    if WEBAPP_URL:
        url = WEBAPP_URL.rstrip("/") + (f"/?tab={tab}" if tab else "")
        rows.append([InlineKeyboardButton(text="🚀 Open", web_app=WebAppInfo(url=url))])
    rows.append([InlineKeyboardButton(text="🔕 Stop tips", callback_data="smart:off")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_one(bot: Bot, uid: int, text: str, tab: str = "") -> str:
    """ok | blocked | fail. Handles Telegram's flood control and users who blocked the bot."""
    for _ in range(3):
        try:
            await bot.send_message(uid, text, reply_markup=_kb(tab), parse_mode=ParseMode.HTML, disable_web_page_preview=True)
            return "ok"
        except TelegramRetryAfter as e:
            await asyncio.sleep(min(int(e.retry_after) + 1, 30))
        except TelegramForbiddenError:
            return "blocked"
        except (TelegramBadRequest, TelegramNetworkError):
            return "fail"
    return "fail"


async def _mark_blocked(uid: int) -> None:
    async with AsyncSessionLocal() as s:
        u = await s.get(User, uid)
        if u:
            u.smart_tips = False
            await s.commit()


async def _claim(uid: int, kind: str, cool_days: int) -> bool:
    if await redis_client.exists(f"smart:k:{uid}:{kind}"):
        return False
    if not await redis_client.set(f"smart:day:{uid}", "1", nx=True, ex=20 * 3600):      # one smart message per user per day
        return False
    await redis_client.set(f"smart:k:{uid}:{kind}", "1", ex=cool_days * 86400)
    return True


def _chunks(seq, n=800):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


async def _signals(s, now: datetime) -> dict:
    """uid -> {"low_budget": ..., "growth": ...}, computed in a few bulk queries (no per-user queries)."""
    from ads import remaining
    from social.models import SocialLink, SocialLinkDay, SocialLinkSnapshot
    sig: dict = {}
    from database import AdPlacement
    from smart.optimizer import advise
    agg = {cid: (int(n), int(v), int(k)) for cid, n, v, k in (await s.execute(select(
        AdPlacement.campaign_id, func.count(AdPlacement.id), func.coalesce(func.sum(AdPlacement.views), 0), func.coalesce(func.sum(AdPlacement.clicks), 0)
    ).where(AdPlacement.status.in_(("posted", "completed"))).group_by(AdPlacement.campaign_id))).all()}
    for c in (await s.execute(select(AdCampaign).where(AdCampaign.status == "active", AdCampaign.budget > 0))).scalars().all():
        pct = int(remaining(c) / c.budget * 100)
        if pct <= 20:
            sig.setdefault(c.advertiser_id, {})["low_budget"] = {"title": c.title[:40], "pct": pct}
        n_, v_, k_ = agg.get(c.id, (0, 0, 0))
        ctr = round(k_ / v_ * 100, 2) if v_ else 0
        tips = advise(c, {"posts": n_, "views": v_, "ctr": ctr}, now)
        if "no_delivery" in tips:
            sig.setdefault(c.advertiser_id, {})["ad_tip"] = ("ad_nodelivery", {"title": c.title[:40]})
        elif "low_ctr" in tips:
            sig.setdefault(c.advertiser_id, {})["ad_tip"] = ("ad_lowctr", {"title": c.title[:40], "ctr": ctr})
    links = (await s.execute(select(SocialLink.id, SocialLink.user_id, SocialLink.name).where(SocialLink.has_stats == 1).limit(50000))).all()
    if not links:
        return sig
    today = now.date()
    d7, d10 = (today - timedelta(days=7)).isoformat(), (today - timedelta(days=11)).isoformat()
    snaps: dict = {}
    clicks: dict = {}
    ids = [l[0] for l in links]
    for part in _chunks(ids):
        for lid, day, fol in (await s.execute(select(SocialLinkSnapshot.link_id, SocialLinkSnapshot.day, SocialLinkSnapshot.followers)
                                              .where(SocialLinkSnapshot.link_id.in_(part), SocialLinkSnapshot.day >= d10))).all():
            snaps.setdefault(lid, []).append((day, fol))
        for lid, c in (await s.execute(select(SocialLinkDay.link_id, func.sum(SocialLinkDay.clicks))
                                       .where(SocialLinkDay.link_id.in_(part), SocialLinkDay.day >= d7).group_by(SocialLinkDay.link_id))).all():
            clicks[lid] = int(c or 0)
    best: dict = {}
    for lid, uid, name in links:
        rows = sorted(snaps.get(lid, []))
        if len(rows) < 2:
            continue
        old = [r for r in rows if r[0] <= d7]
        base = old[-1] if old else rows[0]
        if (datetime.fromisoformat(rows[-1][0]) - datetime.fromisoformat(base[0])).days < 5:
            continue                                             # not enough history for an honest weekly number
        g = {"name": name[:40], "gained": rows[-1][1] - base[1], "clicks": clicks.get(lid, 0)}
        if uid not in best or g["gained"] > best[uid]["gained"]:
            best[uid] = g
    for uid, g in best.items():
        g["stalled"] = g["gained"] <= 0
        sig.setdefault(uid, {})["growth"] = g
    return sig


def _pick(u, sig: dict, now: datetime):
    g = sig.get("low_budget")
    if g:
        return "budget_low", g
    if sig.get("ad_tip"):
        return sig["ad_tip"]
    g = sig.get("growth")
    if g and u.id % 7 == now.weekday():
        if g["stalled"]:
            return "growth_stalled", {"name": g["name"]}
        return "growth_report", {"name": g["name"], "gained": f"{g['gained']:+,}", "clicks": f"{g['clicks']:,}"}
    created = u.created_at if u.created_at.tzinfo else u.created_at.replace(tzinfo=timezone.utc)
    age = (now - created).days
    if 0 <= age <= 2:
        return f"welcome{age}", {"name": u.first_name[:30]}
    last = u.last_active_at if u.last_active_at.tzinfo else u.last_active_at.replace(tzinfo=timezone.utc)
    if (now - last).days >= S.DORMANT_DAYS and u.balance and u.balance > 0:
        return "comeback", {"balance": f"{int(u.balance):,}"}
    yesterday = (now.date() - timedelta(days=1)).isoformat()
    if u.streak_days and u.streak_last == yesterday:             # streak alive, today's bonus not claimed yet
        return "streak", {"streak": u.streak_days}
    return None


_COLS = (User.id, User.first_name, User.language, User.balance, User.streak_days, User.streak_last, User.created_at, User.last_active_at)


def _eligible():
    return (User.is_blocked == False, User.notifications_enabled == True, User.smart_tips == True)    # noqa: E712


async def run_digest(bot: Bot, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    out = {"sent": 0, "blocked": 0, "failed": 0, "skipped": 0}
    async with AsyncSessionLocal() as s:
        sig = await _signals(s, now)
    last_id, seen = 0, 0
    while seen < S.MAX_USERS_PER_RUN:
        async with AsyncSessionLocal() as s:
            users = (await s.execute(select(*_COLS).where(User.id > last_id, *_eligible()).order_by(User.id).limit(500))).all()
        if not users:
            break
        for u in users:
            last_id, seen = u.id, seen + 1
            pick = _pick(u, sig.get(u.id, {}), now)
            if not pick:
                out["skipped"] += 1
                continue
            kind, vals = pick
            k = KINDS[kind]
            if not await _claim(u.id, kind, k["cool"]):
                out["skipped"] += 1
                continue
            res = await send_one(bot, u.id, await render(kind, u.language or "en", vals), k["tab"])
            if res == "blocked":
                await _mark_blocked(u.id)
            out[{"ok": "sent", "blocked": "blocked"}.get(res, "failed")] += 1
            await asyncio.sleep(1 / S.SEND_PER_SECOND)
    logger.info(f"smart digest: {out}")
    try:
        await redis_client.set("smart:last", json.dumps({**out, "at": now.isoformat(timespec="minutes")}), ex=86400 * 14)
    except Exception:
        pass
    return out


# ---------------------------------------------------------------------------------------------- admin-written pushes
def _audience_cond(target: str, now: datetime):
    if target == "new":
        return [User.created_at >= now - timedelta(days=3)]
    if target == "old":
        return [User.last_active_at < now - timedelta(days=S.DORMANT_DAYS)]
    if target == "active":
        return [User.last_active_at >= now - timedelta(days=S.DORMANT_DAYS)]
    if target == "all":
        return []
    if target.isdigit():
        return [User.id == int(target)]
    return None


async def audience_count(session, target: str) -> Optional[int]:
    cond = _audience_cond(target, datetime.now(timezone.utc))
    if cond is None:
        return None
    return int((await session.execute(select(func.count(User.id)).where(*_eligible(), *cond))).scalar() or 0)


async def push_campaign(bot: Bot, target: str, brief: str) -> dict:
    """Send an admin brief to a segment, written per language by Gemini (or the brief itself when Gemini is off)."""
    now = datetime.now(timezone.utc)
    cond = _audience_cond(target, now)
    out = {"sent": 0, "blocked": 0, "failed": 0, "skipped": 0}
    if cond is None:
        return out
    last_id = 0
    while True:
        async with AsyncSessionLocal() as s:
            users = (await s.execute(select(User.id, User.first_name, User.language).where(
                User.id > last_id, *_eligible(), *cond).order_by(User.id).limit(500))).all()
        if not users:
            break
        for u in users:
            last_id = u.id
            if not await redis_client.set(f"smart:adm:{u.id}", "1", nx=True, ex=12 * 3600):    # max one admin push per 12h
                out["skipped"] += 1
                continue
            lang = u.language or "en"
            tpl = await gemini.template("push", lang, brief, ("name",)) if lang != "en" else None
            tpl = tpl or (await gemini.template("push", "en", brief, ("name",))) or brief
            res = await send_one(bot, u.id, _fmt(tpl, {"name": u.first_name[:30]}), "")
            if res == "blocked":
                await _mark_blocked(u.id)
            out[{"ok": "sent", "blocked": "blocked"}.get(res, "failed")] += 1
            await asyncio.sleep(1 / S.SEND_PER_SECOND)
    return out
