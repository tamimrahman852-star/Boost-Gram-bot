"""AI ad copy. Gemini drafts 3 short versions from the advertiser's own description. Output is filtered against rules that keep ads
within YouTube / Meta / Telegram policies (no reward-for-action wording, no guarantees, no links, no income claims). Falls back to
the advertiser's own words when Gemini is unavailable."""
import re
from datetime import datetime, timezone
from typing import List

from database import redis_client
from smart import gemini

DAILY_LIMIT = 10
GOALS = {"subscribe": "get people to subscribe to a YouTube channel", "watch": "get people to watch a video", "follow": "get people to follow a page or profile",
         "visit": "get people to visit a page"}
BUTTONS = {"subscribe": ("🔔 Subscribe", "🔔 সাবস্ক্রাইব"), "watch": ("▶️ Watch now", "▶️ দেখুন"), "follow": ("👍 Follow", "👍 ফলো করুন"), "visit": ("🔗 Open", "🔗 খুলুন")}
_BANNED = ("guarantee", "free money", "100%", "earn money", "make money", "get rich", "sub4sub", "sub for sub", "subscribe to get", "reward", "giveaway",
           "win ", "prize", "airdrop", "bonus", "cash", "viral overnight", "instant", "unlimited", "bot ", "fake", "buy followers", "buy subscribers", "hack")


def clean(text: str, button: str) -> bool:
    low = (text or "").lower()
    if not 20 <= len(text) <= 320 or not 2 <= len(button) <= 28:
        return False
    if "http" in low or "www." in low or "@" in text or "t.me" in low or "<" in text or ">" in text:
        return False
    if any(b in low or b in button.lower() for b in _BANNED):
        return False
    if text.count("!") > 2 or len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text)) > 4:
        return False
    return True


def parse(raw: str) -> List[dict]:
    out = []
    for line in (raw or "").splitlines():
        line = re.sub(r"^\s*(\d+[.)]|[-*•])\s*", "", line).strip()
        if "||" not in line:
            continue
        text, button = [x.strip().strip('"') for x in line.split("||", 1)]
        if clean(text, button):
            out.append({"text": text, "button": button})
    return out[:3]


async def allowed(uid: int) -> bool:
    key = f"adw:{uid}:{datetime.now(timezone.utc).date()}"
    n = await redis_client.incr(key)
    if n == 1:
        await redis_client.expire(key, 90000)
    return n <= DAILY_LIMIT


async def write(brief: str, goal: str, lang: str, niche: str = "") -> dict:
    goal = goal if goal in GOALS else "visit"
    prompt = (
        "You write short ads for a Telegram bot ad marketplace. Write 3 different ads (one per line) that " + GOALS[goal] + ".\n"
        f"Language: {gemini.LANG_NAMES.get(lang, 'English')}. The advertiser describes it like this: \"{brief[:300]}\"" + (f" Niche: {niche}." if niche else "") + "\n"
        "Format of EVERY line exactly: ad text || button label. Rules: ad text 40-220 characters, honest and specific to the description, at most 2 emojis, "
        "button label under 25 characters. Do NOT promise rewards, money, prizes, results or guarantees; do not ask people to subscribe in exchange for anything; "
        "no links, no @usernames, no hashtags, no exaggeration like 'instant' or 'viral'. Output only the 3 lines.")
    raw = await gemini._call(prompt, max_tokens=500)
    variants = parse(raw or "")
    if variants:
        return {"variants": variants, "ai": True}
    b = BUTTONS[goal][1 if lang == "bn" else 0]                  # fallback: the advertiser's own words, tidied
    own = " ".join(brief.split())[:220]
    fb = [{"text": own, "button": b}] if clean(own, b) else []
    return {"variants": fb, "ai": False}
