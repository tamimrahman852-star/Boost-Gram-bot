import asyncio
from datetime import datetime, timezone

from aiogram import Bot

from config import logger
from database import redis_client
from smart import notify, settings as S


async def smart_worker(bot: Bot) -> None:
    """Once a day, at SMART_SEND_HOUR_UTC. A redis key makes sure a restart or a second instance never repeats the run."""
    while True:
        try:
            now = datetime.now(timezone.utc)
            if S.SMART_ENABLED and now.hour == S.SEND_HOUR_UTC and await redis_client.set(f"smart:run:{now.date()}", "1", nx=True, ex=172800):
                await notify.run_digest(bot, now)
        except Exception:
            logger.exception("smart worker")
        await asyncio.sleep(600)
