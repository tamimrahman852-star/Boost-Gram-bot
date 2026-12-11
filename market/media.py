"""Product preview media: up to 3 images + 1 video per product. Bytes live in Telegram (same proven approach as ad media: the file is
sent once to the seller's own private chat, the message is deleted, and the file_id is kept). The Mini App shows media through a
signed, expiring URL that streams the file from Telegram, so the bot token is never exposed."""
import hashlib
import hmac
import time
from typing import Optional, Tuple

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.types import BufferedInputFile

from config import BOT_TOKEN, PUBLIC_URL
from market.service import MarketError

MAX_IMAGES, MAX_VIDEOS = 3, 1
IMAGE_MAX_BYTES, VIDEO_MAX_BYTES = 5 * 1024 * 1024, 20 * 1024 * 1024        # 20 MB keeps the video downloadable through the Bot API
URL_TTL = 6 * 3600


def sniff(data: bytes) -> Optional[str]:
    """Trust the bytes, not the file name or the browser's content type."""
    if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        return "image"
    if data[4:8] == b"ftyp":
        return "video"                                                        # MP4 / MOV
    return None


async def store(bot: Bot, uid: int, data: bytes, kind: str) -> Tuple[str, str]:
    """Returns (file_id, telegram_kind). The temporary message is removed from the seller's chat again."""
    try:
        if kind == "image":
            msg = await bot.send_photo(uid, BufferedInputFile(data, filename="p.jpg"), disable_notification=True)
            fid, tk = (msg.photo[-1].file_id, "photo") if msg.photo else (None, None)
        else:
            msg = await bot.send_video(uid, BufferedInputFile(data, filename="p.mp4"), supports_streaming=True, disable_notification=True)
            fid, tk = (msg.video.file_id, "video") if msg.video else ((msg.animation.file_id, "animation") if msg.animation else (None, None))
    except TelegramForbiddenError:
        raise MarketError("not_bot", "Open the bot chat and press /start first.", "আগে বটে /start দিন।")
    except (TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter):
        raise MarketError("bad_file", "That file could not be uploaded. Use a JPG/PNG/WebP image or an MP4 (H.264) video.", "ফাইলটি আপলোড হয়নি। JPG/PNG/WebP ছবি বা MP4 (H.264) ভিডিও দিন।")
    try:
        await bot.delete_message(uid, msg.message_id)
    except Exception:
        pass
    if not fid:
        raise MarketError("bad_file", "That file is not supported.", "ফাইলটি সমর্থিত নয়।")
    return fid, tk


def _secret() -> bytes:
    return hashlib.sha256(b"mkmedia|" + (BOT_TOKEN or "").encode()).digest()


def _sig(mid: str, exp: int) -> str:
    return hmac.new(_secret(), f"{mid}|{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def url(mid: str, now: Optional[float] = None) -> str:
    exp = int((now or time.time()) + URL_TTL)
    return f"{PUBLIC_URL.rstrip('/')}/api/market/media/{mid}?e={exp}&s={_sig(mid, exp)}"


def verify(mid: str, exp: int, sig: str, now: Optional[float] = None) -> bool:
    return exp >= (now or time.time()) and hmac.compare_digest(_sig(mid, exp), sig or "")


async def fetch(bot: Bot, file_id: str) -> bytes:
    f = await bot.get_file(file_id)
    buf = await bot.download_file(f.file_path)
    return buf.read()
