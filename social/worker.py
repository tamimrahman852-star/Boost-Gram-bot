import asyncio

from config import logger
from social import settings as S
from social.links import sync_links_due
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


async def links_worker():
    """Once a day store the public numbers of every added YouTube link (needs YOUTUBE_API_KEY)."""
    await asyncio.sleep(120)
    while True:
        try:
            if S.YOUTUBE_API_KEY:
                n = await sync_links_due()
                if n:
                    logger.info(f"social: refreshed {n} link(s)")
        except Exception as e:
            logger.warning(f"links worker error: {type(e).__name__}: {e}")
        await asyncio.sleep(S.SYNC_INTERVAL_HOURS * 3600)
