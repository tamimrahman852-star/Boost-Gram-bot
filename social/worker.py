import asyncio

from config import logger
from social import settings as S
from social.service import sync_due


async def social_worker():
    """Once a day (checked every few hours) store a new audience snapshot for each connected account."""
    await asyncio.sleep(90)
    while True:
        try:
            n = await sync_due()
            if n:
                logger.info(f"social: refreshed {n} account(s)")
        except Exception as e:
            logger.warning(f"social worker error: {type(e).__name__}: {e}")
        await asyncio.sleep(S.SYNC_INTERVAL_HOURS * 3600)
