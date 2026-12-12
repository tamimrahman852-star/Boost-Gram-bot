"""Bot side: the menu button, /spin, and admin Approve / Reject buttons on claim alerts."""
from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, Message, WebAppInfo

from config import ADMIN_IDS, WEBAPP_URL, logger
from helpers import esc
from i18n import L
from spin import notify, service as svc
from spin.models import SpinClaim

router = Router()
BTN = "🎡 Lucky Spin Wheel"


class RejectReason(StatesGroup):
    reason = State()


async def _lang(session, uid: int) -> str:
    from sqlalchemy import select
    from database import User
    return (await session.execute(select(User.language).where(User.id == uid))).scalar() or "en"


@router.message(Command("spin"))
@router.message(F.text == BTN)
async def open_wheel(message: Message, session, state: FSMContext):
    await state.clear()
    lang = await _lang(session, message.from_user.id)
    rows = []
    if WEBAPP_URL.startswith("https://"):
        rows.append([Btn(text=L(lang, "🎡 লাকি স্পিন খুলুন", "🎡 Open Lucky Spin"), web_app=WebAppInfo(url=WEBAPP_URL.rstrip("/") + "/?tab=spin"))])
    await message.answer(L(lang, "🎡 <b>BoostGram লাকি স্পিন হুইল</b>\nস্পিন করুন, দারুণ পুরস্কার জিতুন!", "🎡 <b>BoostGram Lucky Spin Wheel</b>\nSpin & Get Amazing Rewards!"),
                         parse_mode=ParseMode.HTML, reply_markup=Kb(inline_keyboard=rows) if rows else None)


def _line(c: SpinClaim) -> str:
    return f"#{c.code} · {esc(svc.label(c.prize_name, c.prize_type, c.duration_days))} · user <code>{c.user_id}</code> · {c.status}"


@router.callback_query(F.data.startswith("sp:ap:"))
async def approve_cb(query: CallbackQuery, session, bot: Bot):
    if query.from_user.id not in ADMIN_IDS:
        return await query.answer()
    try:
        c, changed = await svc.approve(session, query.data[6:], query.from_user.id)
        await session.commit()
    except svc.SpinError as e:
        await session.rollback()
        return await query.answer(e.en[:190], show_alert=True)
    if changed:
        await notify.after_decision(bot, session, c, "approved")
    try:
        await query.message.edit_text(("✅ " if changed else "ℹ️ already handled · ") + _line(c), parse_mode=ParseMode.HTML)
    except Exception:
        pass
    await query.answer()


@router.callback_query(F.data.startswith("sp:rj:"))
async def reject_cb(query: CallbackQuery, state: FSMContext):
    if query.from_user.id not in ADMIN_IDS:
        return await query.answer()
    await state.set_state(RejectReason.reason)
    await state.update_data(claim_id=query.data[6:])
    await query.message.answer("❌ Send the rejection reason in one message (3-300 characters). It is shown to the user. Cancel: /spin")
    await query.answer()


@router.message(RejectReason.reason)
async def got_reason(message: Message, session, state: FSMContext, bot: Bot):
    if (message.text or "").startswith("/"):
        await state.clear()
        raise SkipHandler
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    data = await state.get_data()
    try:
        c, changed = await svc.reject(session, data["claim_id"], message.from_user.id, message.text or "")
        await session.commit()
    except svc.SpinError as e:
        await session.rollback()
        return await message.answer("❌ " + e.en)
    await state.clear()
    if changed:
        await notify.after_decision(bot, session, c, "rejected")
    await message.answer(("✅ Rejected · " if changed else "ℹ️ Already handled · ") + _line(c), parse_mode=ParseMode.HTML)
