"""Every 5 minutes: expire pending claims whose time ran out (stock goes back) and tell the user."""
import asyncio

from aiogram import Bot

from config import logger
from database import AsyncSessionLocal, redis_client
from spin import notify, service as svc


async def spin_worker(bot: Bot) -> None:
    while True:
        try:
            if await redis_client.set("spin:worker", "1", nx=True, ex=270):
                async with AsyncSessionLocal() as s:
                    done = await svc.expire_claims(s)
                    await s.commit()
                    for c in done:
                        await notify.after_decision(bot, s, c, "expired")
                    if done:
                        logger.info(f"spin worker: expired {len(done)} claims")
        except Exception:
            logger.exception("spin worker")
        await asyncio.sleep(300)
