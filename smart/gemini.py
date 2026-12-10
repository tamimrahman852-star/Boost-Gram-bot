"""Gemini (free tier) writes the WORDING only. Every number comes from our own data through {placeholders}, the text is
validated, cached per language for a day, and a built-in template is used whenever Gemini is missing or misbehaves."""
import asyncio
import hashlib
import re
import time
from typing import Iterable, Optional

import aiohttp

from config import logger
from database import redis_client
from smart import settings as S

LANG_NAMES = {
    "en": "English", "bn": "Bengali", "ar": "Arabic", "de": "German", "es": "Spanish", "fa": "Persian", "fr": "French",
    "hi": "Hindi", "id": "Indonesian", "ja": "Japanese", "kk": "Kazakh", "ko": "Korean", "my": "Burmese", "pt": "Portuguese",
    "ru": "Russian", "th": "Thai", "tr": "Turkish", "uk": "Ukrainian", "uz": "Uzbek", "vi": "Vietnamese", "zh": "Chinese",
}
last_error = [""]                                             # why the last call failed (shown by /gemini)
_good: list = []                                                # the model name that last worked
_FALLBACK = ("gemini-2.5-flash", "gemini-flash-latest", "gemini-2.0-flash")


def _MODELS():
    return ([S.GEMINI_MODEL] if S.GEMINI_MODEL else []) + list(_FALLBACK)


_lock = asyncio.Lock()
_last = [0.0]
_PH = re.compile(r"\{(\w+)\}")


async def _call(prompt: str, max_tokens: int = 300) -> Optional[str]:
    if not S.GEMINI_API_KEY:
        last_error[0] = "GEMINI_API_KEY is not set"
        return None
    async with _lock:                                           # ~12 requests a minute, inside the free quota
        wait = 5.0 - (time.monotonic() - _last[0])
        if wait > 0:
            await asyncio.sleep(wait)
        _last[0] = time.monotonic()
    order = ([_good[0]] if _good else []) + [m for m in dict.fromkeys(_MODELS()) if not _good or m != _good[0]]
    for attempt in range(3):                                    # busy servers (503/429) usually recover within seconds
        transient = False
        for model in order:                                     # only the key is required: retired or busy model -> try the next
            body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.7, "maxOutputTokens": max_tokens}}
            if "2.5" in model:
                body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}      # short messages do not need "thinking"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20, connect=8)) as s:
                    async with s.post(url, json=body, headers={"x-goog-api-key": S.GEMINI_API_KEY}) as r:
                        if r.status != 200:
                            last_error[0] = f"HTTP {r.status} on {model}"
                            if r.status in (429, 500, 502, 503, 504):
                                transient = True                # Google is busy / quota burst: not our fault, try again
                                continue
                            if r.status in (400, 404) and model != order[-1]:
                                continue                        # unknown / retired model name
                            logger.warning(f"gemini http {r.status} ({model})")
                            return None
                        js = await r.json()
                text = (js["candidates"][0]["content"]["parts"][0]["text"] or "").strip()
                if not text:
                    last_error[0] = f"empty reply from {model}"
                    continue
                _good[:] = [model]
                last_error[0] = ""
                return text
            except aiohttp.ClientConnectorError:
                last_error[0] = "cannot connect to Google (the server's network may block generativelanguage.googleapis.com)"
                logger.warning("gemini: cannot connect")
                return None
            except asyncio.TimeoutError:
                last_error[0] = f"timeout on {model} (no answer within 20s)"
                transient = True
                continue                                        # slow model: try the next one
            except Exception as e:                              # odd payload etc.: never break a run
                last_error[0] = f"{type(e).__name__} on {model}"
                continue
        if not transient or attempt == 2:
            break
        await asyncio.sleep(4 * (attempt + 1))                  # 4s, then 8s
    if last_error[0]:
        logger.warning(f"gemini gave up: {last_error[0]}")
    return None


def valid(text: Optional[str], allowed: Iterable[str]) -> bool:
    if not text or not 15 <= len(text) <= 420:
        return False
    low = text.lower()
    if "http" in low or "www." in low or "<" in text or ">" in text or "t.me" in low:
        return False
    return set(_PH.findall(text)) <= set(allowed)


async def template(kind: str, lang: str, brief: str, allowed: Iterable[str]) -> Optional[str]:
    """A short message with placeholders for `kind` in `lang`, or None (caller then uses its own fallback)."""
    allowed = sorted(set(allowed))
    key = "smart:tpl:" + hashlib.sha1(f"{kind}|{lang}|{brief}|{','.join(allowed)}".encode()).hexdigest()[:24]
    try:
        cached = await redis_client.get(key)
    except Exception:
        cached = None
    if cached:
        return cached
    ph = ", ".join("{" + a + "}" for a in allowed) or "(none)"
    prompt = (
        "You write one short push message for a Telegram bot that helps YouTube, Facebook and Instagram creators grow and run ads.\n"
        f"Language: {LANG_NAMES.get(lang, 'English')}. Purpose: {brief}\n"
        "Rules: at most 240 characters; friendly and concrete; at most 2 emojis; use ONLY these placeholders, written exactly "
        f"like this: {ph}; never invent numbers, prices, rewards, deadlines, names, or claims about other users or about how busy "
        "the bot is; no links, no hashtags, no HTML. Output only the message text.")
    text = await _call(prompt)
    if text:
        text = text.strip().strip('"').strip()
    if not valid(text, allowed):
        return None
    try:
        await redis_client.set(key, text, ex=86400 * 3)
    except Exception:
        pass
    return text


async def self_test() -> dict:
    """Used by the admin command /gemini: one tiny real call, and a plain-language reason when it fails."""
    text = await _call("Write one short friendly sentence in Bengali welcoming a new creator. Output only the sentence.")
    return {"ok": bool(text), "model": _good[0] if _good else None, "sample": text, "error": last_error[0]}
