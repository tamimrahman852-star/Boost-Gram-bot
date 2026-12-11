"""Background jobs (every 10 minutes, guarded by a redis lock so two instances never double-run):
expire ended Premium Seller subscriptions, send ONE renewal reminder before expiry, auto-release delivered orders after the
review period, cancel unpaid orders. Messages are transactional only (no promotions)."""
import asyncio
from datetime import timedelta

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb
from sqlalchemy import select

from config import logger
from database import AsyncSessionLocal, User, redis_client
from helpers import esc
from i18n import L
from market import cfg, service as svc
from market.models import MkSubscription


async def _say(bot: Bot, uid: int, text: str, kb: Kb = None):
    try:
        await bot.send_message(uid, text, reply_markup=kb, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    except Exception:
        pass


async def _lang(s, uid: int) -> str:
    return (await s.execute(select(User.language).where(User.id == uid))).scalar() or "en"


async def run_once(bot: Bot) -> dict:
    out = {"expired": 0, "reminded": 0, "released": 0, "cancelled": 0}
    async with AsyncSessionLocal() as s:
        lost = await svc.expire_subs(s)
        await s.commit()
        for uid in lost:
            lang = await _lang(s, uid)
            out["expired"] += 1
            await _say(bot, uid, L(lang, "⭐ আপনার প্রিমিয়াম সেলার মেয়াদ শেষ। নতুন পণ্য যোগ করা যাবে না ও আপনার তালিকা লুকানো থাকবে। চলমান অর্ডার শেষ করা যাবে।", "⭐ Your Premium Seller subscription ended. You can't list new products and your listings are hidden. Orders already in escrow can still be completed."),
                       Kb(inline_keyboard=[[Btn(text=L(lang, "🔄 রিনিউ", "🔄 Renew"), callback_data="mk:prem")]]))
    async with AsyncSessionLocal() as s:
        c = await cfg.all_values(s)
        horizon = svc.utcnow() + timedelta(days=cfg.as_int(c, "renewal_reminder_days"))
        subs = (await s.execute(select(MkSubscription).where(MkSubscription.status == "active", MkSubscription.reminded == 0, MkSubscription.expires_at <= horizon,
                                                              MkSubscription.expires_at > svc.utcnow()))).scalars().all()
        for sub in subs:
            last = await svc.active_sub(s, sub.user_id)               # only remind if this is the latest paid period
            if last and last.id == sub.id:
                lang = await _lang(s, sub.user_id)
                await _say(bot, sub.user_id, L(lang, f"⏰ আপনার প্রিমিয়াম সেলার <b>{svc.aware(sub.expires_at):%Y-%m-%d}</b> তারিখে শেষ হবে। রিনিউ করলে তালিকা চালু থাকবে।", f"⏰ Your Premium Seller ends on <b>{svc.aware(sub.expires_at):%Y-%m-%d}</b>. Renew to keep your listings visible."),
                           Kb(inline_keyboard=[[Btn(text=L(lang, "🔄 রিনিউ", "🔄 Renew"), callback_data="mk:prem")]]))
                out["reminded"] += 1
            sub.reminded = 1
        await s.commit()
    async with AsyncSessionLocal() as s:
        done = await svc.auto_release_due(s)
        await s.commit()
        for o in done:
            out["released"] += 1
            bl, sl = await _lang(s, o.buyer_id), await _lang(s, o.seller_id)
            await _say(bot, o.buyer_id, L(bl, f"✅ অর্ডার #{o.id[:8]} এর পর্যালোচনার সময় শেষ, পেমেন্ট সেলারকে ছাড়া হয়েছে।", f"✅ Review period for order #{o.id[:8]} ended; the payment was released to the seller."))
            await _say(bot, o.seller_id, L(sl, f"✅ অর্ডার সম্পন্ন: {esc(o.title_snap)}। +{o.seller_stars:,}⭐ আপনার ব্যালেন্সে।", f"✅ Order completed: {esc(o.title_snap)}. +{o.seller_stars:,}⭐ added to your balance."))
        out["cancelled"] = await svc.cancel_stale(s)
        await svc.purge_orphan_media(s)
        await s.commit()
    return out


async def market_worker(bot: Bot) -> None:
    while True:
        try:
            if await redis_client.set("mk:worker", "1", nx=True, ex=540):
                res = await run_once(bot)
                if any(res.values()):
                    logger.info(f"market worker: {res}")
        except Exception:
            logger.exception("market worker")
        await asyncio.sleep(600)
