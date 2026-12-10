import asyncio
import json
import uuid

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from config import ADMIN_IDS, logger
from database import User, redis_client
from smart import gemini, notify, settings as S

router = Router()
HELP = ("Usage: /push <new|old|active|all|user_id> | <what to tell them>\n"
        "new = joined in the last 3 days, old = inactive 7+ days, active = used the bot in the last 7 days.\n"
        "Gemini writes it in each user's language. Users who blocked the bot or stopped tips are skipped, and nobody gets more than one admin push per 12 hours.")


@router.callback_query(F.data == "smart:off")
async def tips_off(query: CallbackQuery, session):
    u = (await session.execute(select(User).where(User.id == query.from_user.id))).scalar_one_or_none()
    if u:
        u.smart_tips = False
        await session.commit()
    await query.answer("🔕 Tips are off. You can turn them on again in Settings.", show_alert=True)
    try:
        await query.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


@router.message(Command("push"))
async def push_cmd(message: Message, command: CommandObject, session):
    if message.from_user.id not in ADMIN_IDS:
        return
    args = (command.args or "")
    if "|" not in args:
        return await message.answer(HELP)
    target, brief = [x.strip() for x in args.split("|", 1)]
    brief = brief[:600]
    n = await notify.audience_count(session, target.lower())
    if n is None or not brief:
        return await message.answer(HELP)
    sample = await gemini.template("push", "en", brief, ("name",)) if S.GEMINI_API_KEY else None
    token = uuid.uuid4().hex[:10]
    await redis_client.set(f"smart:push:{token}", json.dumps({"t": target.lower(), "b": brief}), ex=900)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"✅ Send to {n}", callback_data=f"smart:go:{token}"),
                                                InlineKeyboardButton(text="❌ Cancel", callback_data="smart:no")]])
    await message.answer(f"👥 Audience: {n} users ({target})\n\nPreview (English):\n{sample or brief}", reply_markup=kb)


@router.callback_query(F.data == "smart:no")
async def push_no(query: CallbackQuery):
    if query.from_user.id in ADMIN_IDS:
        await query.message.edit_text("Cancelled.")


@router.callback_query(F.data.startswith("smart:go:"))
async def push_go(query: CallbackQuery, bot: Bot):
    if query.from_user.id not in ADMIN_IDS:
        return await query.answer()
    token = query.data.split(":", 2)[2]
    raw = await redis_client.get(f"smart:push:{token}")
    if not raw:
        return await query.answer("Expired. Run /push again.", show_alert=True)
    await redis_client.delete(f"smart:push:{token}")
    job = json.loads(raw)
    await query.message.edit_text("⏳ Sending…")
    admin = query.from_user.id

    async def run():
        try:
            res = await notify.push_campaign(bot, job["t"], job["b"])
            await bot.send_message(admin, f"✅ Done: {res}")
        except Exception as e:
            logger.exception("push failed")
            await bot.send_message(admin, f"❌ Failed: {type(e).__name__}")
    asyncio.create_task(run())
    await query.answer()


HINTS = {"400": "the key looks invalid or was copied wrongly", "403": "the key is not allowed (check that the Generative Language API is enabled for it)",
         "429": "free quota reached, try again later", "404": "no available model was found for this key",
         "503": "Google's model servers are busy right now (temporary, not your key); try /gemini again in a few minutes",
         "timeout": "Google answered too slowly or the hosting network is slow/blocked toward Google", "cannot connect": "the hosting network cannot reach Google (firewall or region)"}


@router.message(Command("gemini"))
async def gemini_status(message: Message):
    """Admin: is Gemini working right now?"""
    if message.from_user.id not in ADMIN_IDS:
        return
    if not S.GEMINI_API_KEY:
        return await message.answer("❌ GEMINI_API_KEY is not set on the server. Add it and redeploy.")
    await message.answer("⏳ Testing Gemini…")
    r = await gemini.self_test()
    if r["ok"]:
        return await message.answer(f"✅ Gemini works.\nModel: {r['model']}\nSample: {r['sample']}")
    err = r["error"] or "unknown"
    hint = next((v for k, v in HINTS.items() if f"HTTP {k}" in err or k in err), "")
    await message.answer(f"❌ Gemini failed: {err}" + (f"\nLikely: {hint}" if hint else "") + "\nUntil it works the bot uses its built-in English/Bengali messages.")


@router.message(Command("owner"))
async def owner_stats(message: Message, session):
    if message.from_user.id not in ADMIN_IDS:
        return
    from smart.owner import snapshot
    await message.answer(await snapshot(session))


@router.message(Command("digest"))
async def digest_now(message: Message, bot: Bot):
    """Admin: run today's smart digest right now (same rules and caps as the daily run)."""
    if message.from_user.id not in ADMIN_IDS:
        return
    await message.answer("⏳ Running the digest…")
    res = await notify.run_digest(bot)
    await message.answer(f"✅ {res}")
