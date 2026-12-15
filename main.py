import asyncio
import time
import traceback
import uvicorn
from sqlalchemy import select

from aiogram import Bot, Dispatcher, BaseMiddleware
from aiogram.types import BotCommand, ErrorEvent, Message, CallbackQuery
from aiogram.fsm.storage.redis import RedisStorage

from config import BOT_TOKEN, PORT, ADMIN_IDS, WEBAPP_URL, BusinessRules, logger
from database import AsyncSessionLocal, redis_client, User, ensure_new_tables
from localization import L10N
from i18n_filters import is_menu_text
import i18n
from helpers import alert_admins, esc
from web import fastapi_app
from workers import retention_worker

# Handlers import
from handlers.start import router as start_router
from handlers.cabinet import router as cabinet_router
from handlers.earnings import router as earnings_router
from handlers.promote import router as promote_router
from handlers.promote_channel import router as promote_channel_router
from handlers.promote_group import router as promote_group_router
from handlers.promote_my_tasks import router as promote_my_tasks_router
from handlers.checks import router as checks_router
from handlers.static import router as static_router
from handlers.admin import router as admin_router
from handlers.deposits import router as deposits_router
from handlers.vouchers import router as vouchers_router
from handlers.history import router as history_router
from handlers.proofs import router as proofs_router
from handlers.retention import router as retention_router
from handlers.broadcast import router as broadcast_router
from handlers.ads import router as ads_router
from ads import ads_worker, migrate_ads_buttons, migrate_ads_v2
from smart.handlers import router as smart_router
from market.handlers import router as market_router
from market.models import ensure_market_tables
from billing.handlers import router as billing_router
from spin.handlers import router as spin_router
from spin.models import ensure_spin_tables
from spin.worker import spin_worker
from market.worker import market_worker
from smart.worker import smart_worker
from ton import ton_worker
from social import settings as social_settings
from social.models import ensure_social_tables
from social.worker import links_worker, social_worker


class DBSessionMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        async with AsyncSessionLocal() as session:
            data["session"] = session
            return await handler(event, data)


class GuardMiddleware(BaseMiddleware):
    """Runs for every message/callback:
    1. per-user flood limit (stops scripts hammering the bot)
    2. blocked users are cut off completely (admins excepted)
    3. tapping a main-menu button always aborts a half-finished input flow
    """

    async def __call__(self, handler, event, data):
        tg_user = data.get("event_from_user")
        if tg_user is None:
            return await handler(event, data)
        uid = tg_user.id

        key = f"rl:{uid}:{int(time.time())}"
        hits = await redis_client.incr(key)
        if hits == 1:
            await redis_client.expire(key, 3)
        if hits > BusinessRules.RATE_LIMIT_PER_SECOND:
            if isinstance(event, CallbackQuery) and hits == BusinessRules.RATE_LIMIT_PER_SECOND + 1:
                try:
                    await event.answer("⚠️ Too fast!", show_alert=False)
                except Exception:
                    pass
            return None

        if uid not in ADMIN_IDS:
            session = data["session"]
            blocked = (await session.execute(select(User.is_blocked).where(User.id == uid))).scalar()
            if blocked:
                if isinstance(event, Message):
                    await event.answer("🚫 Your account is blocked.")
                elif isinstance(event, CallbackQuery):
                    await event.answer("🚫 Your account is blocked.", show_alert=True)
                return None

        is_tap = isinstance(event, Message) and (is_menu_text(event.text) or (event.text or "").startswith("/"))
        if is_tap and is_menu_text(event.text):
            state = data.get("state")
            if state is not None:
                await state.clear()

        result = await handler(event, data)

        # Menu taps and commands vanish from the chat once the bot has answered; only the result stays.
        if is_tap and event.chat.type == "private":
            try:
                await event.delete()
            except Exception:
                pass
        return result


async def main():
    await ensure_new_tables()
    try:
        await ensure_social_tables()
    except Exception as e:
        logger.warning(f"social tables skipped: {e}")
    try:
        await ensure_spin_tables()
        from spin.service import seed_default_wheel
        async with AsyncSessionLocal() as _s:                 # first start: the old hard-coded wheel becomes an editable one
            if await seed_default_wheel(_s):
                logger.info("Lucky Spin: default wheel created from the previous prize list")
            await _s.commit()
    except Exception as e:
        logger.warning(f"spin tables skipped: {e}")
    try:
        await ensure_market_tables()
    except Exception as e:
        logger.warning(f"market tables skipped: {e}")
    try:
        await migrate_ads_buttons()
    except Exception as e:
        logger.warning(f"ads button columns skipped: {e}")
    try:
        await migrate_ads_v2()
    except Exception as e:
        logger.warning(f"ads migration skipped: {e}")
    await i18n.load_cache()
    if i18n.auto_enabled():
        i18n_task = asyncio.create_task(i18n.background_loop())  # noqa: F841 (keep a reference)
    storage = RedisStorage(redis=redis_client)
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=storage)

    # Middleware registration
    dp.message.outer_middleware(DBSessionMiddleware())
    dp.callback_query.outer_middleware(DBSessionMiddleware())
    dp.pre_checkout_query.outer_middleware(DBSessionMiddleware())
    dp.chat_member.outer_middleware(DBSessionMiddleware())
    dp.message.outer_middleware(GuardMiddleware())
    dp.callback_query.outer_middleware(GuardMiddleware())

    # Routers registration
    dp.include_router(smart_router)
    dp.include_router(billing_router)  # /stars_credit (admin recovery of a failed Stars top-up)
    dp.include_router(spin_router)    # Lucky Spin menu button + admin claim buttons (own texts/callbacks only)
    dp.include_router(market_router)  # marketplace: only its own payloads/callbacks/texts, registered before the older routers
    dp.include_router(start_router)
    dp.include_router(cabinet_router)
    dp.include_router(earnings_router)
    dp.include_router(promote_router)
    dp.include_router(promote_channel_router)
    dp.include_router(promote_group_router)
    dp.include_router(promote_my_tasks_router)
    dp.include_router(checks_router)
    dp.include_router(static_router)
    dp.include_router(deposits_router)
    dp.include_router(vouchers_router)
    dp.include_router(history_router)
    dp.include_router(proofs_router)
    dp.include_router(retention_router)
    dp.include_router(broadcast_router)
    dp.include_router(ads_router)
    dp.include_router(admin_router)

    await bot.set_my_commands([BotCommand(command="start", description="🚀 Start")])
    if WEBAPP_URL.startswith("https://"):
        try:
            from aiogram.types import MenuButtonWebApp, WebAppInfo
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="🚀 App", web_app=WebAppInfo(url=WEBAPP_URL)))
        except Exception as e:
            logger.warning(f"could not set Mini App menu button: {e}")

    @dp.error()
    async def on_error(event: ErrorEvent):
        logger.exception(f"Error: {event.exception}")
        tb = "".join(traceback.format_exception(type(event.exception), event.exception, event.exception.__traceback__))[-3000:]
        await alert_admins(bot, f"🚨 <b>Error</b>\n<pre>{esc(tb)}</pre>")
        return True

    # Start background retention worker
    worker_task = asyncio.create_task(retention_worker(bot))  # noqa: F841 (keep reference)
    ton_task = asyncio.create_task(ton_worker(bot))  # noqa: F841 (TON deposits)
    spin_task = asyncio.create_task(spin_worker(bot))  # noqa: F841 (expires unclaimed spin prizes)
    market_task = asyncio.create_task(market_worker(bot))  # noqa: F841 (subscription expiry/reminders, escrow auto-release)
    smart_task = asyncio.create_task(smart_worker(bot))  # noqa: F841 (useful daily nudges, Gemini-written)
    ads_task = asyncio.create_task(ads_worker(bot))  # noqa: F841 (channel-monetization scheduler)
    if social_settings.LINKS_ENABLED:
        links_task = asyncio.create_task(links_worker())  # noqa: F841 (daily public numbers of added links)
    if social_settings.SOCIAL_ENABLED:
        social_task = asyncio.create_task(social_worker())  # noqa: F841 (daily audience snapshots of connected accounts)

    # Start FastAPI server in background or via uvicorn runner
    uv_config = uvicorn.Config(fastapi_app, host="0.0.0.0", port=PORT, log_level="warning")
    server = uvicorn.Server(uv_config)

    logger.info("Bot starting...")
    await asyncio.gather(
        dp.start_polling(bot),
        server.serve(),
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped.")
