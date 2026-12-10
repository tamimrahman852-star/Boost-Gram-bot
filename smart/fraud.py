"""Click-fraud filter for ad clicks. Rule based and free. A filtered click still redirects the visitor, it just is not counted
or billed. Filtered clicks are tallied per campaign so the advertiser can see what was removed."""
import time
from datetime import datetime, timezone

from database import redis_client

_BAD_UA = ("python", "curl", "wget", "okhttp", "httpclient", "libwww", "scrapy", "headless", "phantom", "selenium", "go-http", "java/", "axios", "node-fetch")
MAX_PER_VISITOR = 5          # distinct placements of one campaign one visitor may click per day
MAX_BURST_10S = 40           # clicks on one campaign within 10 seconds


def bad_agent(ua: str) -> bool:
    ua = (ua or "").lower()
    return len(ua) < 12 or any(x in ua for x in _BAD_UA)


async def check(cid: str, visitor: str, ua: str) -> str:
    """"" when the click is fine, otherwise the reason it is filtered."""
    if bad_agent(ua):
        return "agent"
    try:
        n = await redis_client.incr(f"fr:v:{cid}:{visitor}")
        if n == 1:
            await redis_client.expire(f"fr:v:{cid}:{visitor}", 86400)
        if n > MAX_PER_VISITOR:
            return "repeat"
        bucket = int(time.time() // 10)
        b = await redis_client.incr(f"fr:b:{cid}:{bucket}")
        if b == 1:
            await redis_client.expire(f"fr:b:{cid}:{bucket}", 30)
        if b > MAX_BURST_10S:
            return "burst"
    except Exception:
        return ""                                               # never lose real clicks because redis hiccuped
    return ""


async def record(cid: str, reason: str) -> None:
    try:
        day = datetime.now(timezone.utc).date().isoformat()
        await redis_client.hincrby(f"fr:blk:{cid}", f"{day}:{reason}", 1)
        await redis_client.incr(f"fr:day:{day}")
        await redis_client.expire(f"fr:day:{day}", 86400 * 3)
        await redis_client.expire(f"fr:blk:{cid}", 86400 * 45)
    except Exception:
        pass


async def filtered_total(cid: str) -> dict:
    try:
        raw = await redis_client.hgetall(f"fr:blk:{cid}")
    except Exception:
        return {"total": 0, "by": {}}
    by = {}
    for k, v in raw.items():
        r = k.split(":", 1)[-1]
        by[r] = by.get(r, 0) + int(v)
    return {"total": sum(by.values()), "by": by}
