"""Telegram messages for the wheel. Texts come from admin-editable templates (spin_settings); placeholders are filled by the server and HTML-escaped."""
import html
import re

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, WebAppInfo
from sqlalchemy import select

from config import ADMIN_IDS, WEBAPP_URL, logger
from database import User
from spin import service as svc, settings as SS

_PH = re.compile(r"\{(\w+)\}")


def _fmt(tpl: str, vals: dict) -> str:
    return _PH.sub(lambda m: html.escape(str(vals.get(m.group(1), "")), quote=False), html.escape(tpl, quote=False))


async def text(session, key: str, lang: str, vals: dict, st: dict = None) -> str:
    st = st or await SS.load(session)
    tpl = (st.get(key) or "").strip()
    if not tpl:
        en, bn = SS.TEMPLATE_DEFAULTS[key]
        tpl = bn if lang == "bn" else en
    return _fmt(tpl, vals)


def claim_vals(c, lang: str = "en") -> dict:
    return {"prize": svc.label(c.prize_name, c.prize_type, c.duration_days), "value": f"{c.prize_value:,.0f}", "claim": c.code, "user_id": c.user_id, "reason": c.reject_reason or "",
            "duration": c.duration_days, "wheel": c.wheel_name}


def _app_kb(extra=None):
    rows = list(extra or [])
    if WEBAPP_URL.startswith("https://"):
        rows.append([Btn(text="🎡 Open Lucky Spin", web_app=WebAppInfo(url=WEBAPP_URL.rstrip("/") + "/?tab=spin"))])
    return Kb(inline_keyboard=rows) if rows else None


async def send(bot: Bot, uid: int, msg: str, kb=None) -> bool:
    try:
        await bot.send_message(uid, msg, reply_markup=kb, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        return True
    except Exception:
        return False                                              # blocked the bot etc.: never fail a spin because of a message


async def _lang(session, uid: int) -> str:
    return (await session.execute(select(User.language).where(User.id == uid))).scalar() or "en"


async def after_spin(bot: Bot, session, result: dict) -> None:
    """User message (automatic or waiting for approval) and, for manual prizes that are pending, the admin alert with action buttons."""
    claim = result.get("claim")
    if not claim:
        return
    c = await session.get(svc.SpinClaim, claim["id"])
    if not c:
        return
    lang = await _lang(session, c.user_id)
    vals = claim_vals(c, lang)
    key = "tpl_auto" if c.status == "delivered" else "tpl_manual"
    await send(bot, c.user_id, await text(session, key, lang, vals), _app_kb())
    if c.status == "pending":                                      # needs a person (manual mode, or auto delivery that needs attention)
        msg = await text(session, "tpl_admin_new", "en", vals) + (f"\n⚠️ {html.escape(c.note)}" if c.note else "")
        kb = Kb(inline_keyboard=[[Btn(text="✅ Approve", callback_data=f"sp:ap:{c.id}"), Btn(text="❌ Reject", callback_data=f"sp:rj:{c.id}")]])
        for aid in ADMIN_IDS:
            await send(bot, aid, msg, kb)


async def after_decision(bot: Bot, session, c, event: str) -> None:
    """event: approved | rejected | expired  -> message to the winner."""
    lang = await _lang(session, c.user_id)
    key = {"approved": "tpl_approved", "rejected": "tpl_rejected", "expired": "tpl_expired"}[event]
    await send(bot, c.user_id, await text(session, key, lang, claim_vals(c, lang)), _app_kb())
