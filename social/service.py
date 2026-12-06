import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, func, select

from config import BOT_TOKEN, logger
from database import AsyncSessionLocal, redis_client
from social import providers, settings as S
from social.crypto import decrypt, encrypt
from social.models import SocialAccount, SocialSnapshot

_KEY = hashlib.sha256(b"social-state:" + BOT_TOKEN.encode()).digest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aw(dt: Optional[datetime]) -> Optional[datetime]:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------------------------------------ OAuth state (CSRF-safe, single use)
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


async def make_state(uid: int, provider: str) -> str:
    nonce = secrets.token_urlsafe(12)
    body = _b64(json.dumps({"u": uid, "p": provider, "n": nonce, "e": int(time.time()) + S.STATE_TTL}, separators=(",", ":")).encode())
    await redis_client.set(f"soc:n:{nonce}", "1", ex=S.STATE_TTL)
    return body + "." + hmac.new(_KEY, body.encode(), hashlib.sha256).hexdigest()[:32]


async def read_state(state: str):
    """-> (uid, provider) or None. The state works exactly once."""
    try:
        body, sig = state.split(".", 1)
        if not hmac.compare_digest(sig, hmac.new(_KEY, body.encode(), hashlib.sha256).hexdigest()[:32]):
            return None
        d = json.loads(_unb64(body))
        if d["e"] < time.time() or not await redis_client.delete(f"soc:n:{d['n']}"):
            return None
        return int(d["u"]), str(d["p"])
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------ connect / sync / disconnect
async def _upsert(session, uid: int, provider: str, ext_id: str, *, name, username, token, refresh=None,
                  expires_in=None, scopes="", meta_uid=None) -> SocialAccount:
    acc = (await session.execute(select(SocialAccount).where(
        SocialAccount.user_id == uid, SocialAccount.provider == provider, SocialAccount.external_id == ext_id))).scalar_one_or_none()
    if acc is None:
        acc = SocialAccount(user_id=uid, provider=provider, external_id=ext_id, name=name, access_token_enc="")
        session.add(acc)
    acc.name, acc.username, acc.scopes = (name or acc.name)[:255], username, scopes[:500]
    acc.access_token_enc = encrypt(token)
    if refresh:
        acc.refresh_token_enc = encrypt(refresh)
    acc.token_expires_at = _now() + timedelta(seconds=int(expires_in)) if expires_in else None
    acc.provider_user_id = meta_uid or acc.provider_user_id
    acc.status, acc.last_error = "active", None
    return acc


async def connect_with_code(session, uid: int, provider: str, code: str) -> int:
    """Finish an OAuth round-trip. Returns how many accounts were connected."""
    have = (await session.execute(select(func.count(SocialAccount.id)).where(SocialAccount.user_id == uid))).scalar() or 0
    room = max(0, S.MAX_ACCOUNTS_PER_USER - have)
    accs = []
    if provider == "youtube":
        tok = await providers.google_exchange(code)
        ch = await providers.youtube_channel(tok["access_token"])
        known = (await session.execute(select(SocialAccount.id).where(
            SocialAccount.user_id == uid, SocialAccount.provider == "youtube", SocialAccount.external_id == ch["external_id"]))).first()
        if not known and room < 1:
            raise providers.ProviderError("You reached the limit of connected accounts.")
        accs.append(await _upsert(session, uid, "youtube", ch["external_id"], name=ch["name"], username=ch["username"],
                                  token=tok["access_token"], refresh=tok.get("refresh_token"), expires_in=tok.get("expires_in"),
                                  scopes=tok.get("scope", " ".join(providers.GOOGLE_SCOPES))))
    else:
        tok = await providers.meta_exchange(code)
        meta_uid, found = await providers.meta_accounts(tok["access_token"])
        if not found:
            raise providers.ProviderError("No Facebook Page was found. Select at least one Page when Facebook asks.")
        for a in found:
            known = (await session.execute(select(SocialAccount.id).where(
                SocialAccount.user_id == uid, SocialAccount.provider == a["provider"], SocialAccount.external_id == a["external_id"]))).first()
            if not known:
                if room < 1:
                    continue
                room -= 1
            accs.append(await _upsert(session, uid, a["provider"], a["external_id"], name=a["name"], username=a["username"],
                                      token=a["token"], scopes=",".join(providers.META_SCOPES), meta_uid=meta_uid))
    await session.commit()
    for a in accs:
        await sync_account(session, a)
    return len(accs)


async def _fresh_token(session, acc: SocialAccount) -> str:
    token = decrypt(acc.access_token_enc)
    exp = _aw(acc.token_expires_at)
    if acc.provider == "youtube" and exp and exp - _now() < timedelta(seconds=120):
        if not acc.refresh_token_enc:
            raise providers.ProviderError("Please reconnect this account.", True)
        r = await providers.google_refresh(decrypt(acc.refresh_token_enc))
        token = r["access_token"]
        acc.access_token_enc = encrypt(token)
        acc.token_expires_at = _now() + timedelta(seconds=int(r.get("expires_in") or 3600))
    return token


async def sync_account(session, acc: SocialAccount) -> bool:
    try:
        token = await _fresh_token(session, acc)
        ov = await providers.overview(acc.provider, acc.external_id, token)
    except (providers.ProviderError, ValueError) as e:
        acc.last_error = str(e)[:200]
        if isinstance(e, ValueError) or getattr(e, "reauth", False):
            acc.status = "needs_reauth"
        await session.commit()
        return False
    day = date.today().isoformat()
    snap = (await session.execute(select(SocialSnapshot).where(SocialSnapshot.account_id == acc.id, SocialSnapshot.day == day))).scalar_one_or_none()
    if snap is None:
        snap = SocialSnapshot(account_id=acc.id, day=day)
        session.add(snap)
    snap.followers, snap.views, snap.posts = int(ov.get("followers") or 0), int(ov.get("views") or 0), int(ov.get("posts") or 0)
    snap.extra = json.dumps({"daily": ov.get("daily") or [], "top": ov.get("top") or []}, separators=(",", ":"))[:60000]
    acc.name = (ov.get("name") or acc.name)[:255]
    acc.username = ov.get("username") or acc.username
    acc.last_sync_at, acc.last_error, acc.status = _now(), None, "active"
    await session.commit()
    return True


async def disconnect(session, acc: SocialAccount) -> None:
    if acc.provider == "youtube":
        try:                                    # Google: revoking the refresh token revokes the whole grant
            await providers.google_revoke(decrypt(acc.refresh_token_enc or acc.access_token_enc))
        except ValueError:
            pass
    await session.execute(delete(SocialSnapshot).where(SocialSnapshot.account_id == acc.id))
    await session.delete(acc)
    await session.commit()


async def delete_meta_user(session, meta_uid: str) -> int:
    rows = (await session.execute(select(SocialAccount).where(
        SocialAccount.provider_user_id == meta_uid, SocialAccount.provider.in_(("facebook", "instagram"))))).scalars().all()
    for a in rows:
        await session.execute(delete(SocialSnapshot).where(SocialSnapshot.account_id == a.id))
        await session.delete(a)
    await session.commit()
    return len(rows)


# ------------------------------------------------------------------------------------------------ analysis (rule based, no guessing)
def _delta(series: list, n: int) -> Optional[int]:
    if len(series) < 2:
        return None
    last = date.fromisoformat(series[-1]["d"])
    base = next((p for p in series if date.fromisoformat(p["d"]) >= last - timedelta(days=n)), series[0])
    return series[-1]["f"] - base["f"]


async def _snapshots(session, acc_id: str, days: int = 90) -> list:
    since = (date.today() - timedelta(days=days)).isoformat()
    return (await session.execute(select(SocialSnapshot).where(
        SocialSnapshot.account_id == acc_id, SocialSnapshot.day >= since).order_by(SocialSnapshot.day))).scalars().all()


def _series(acc: SocialAccount, snaps: list, daily: list) -> list:
    series = [{"d": s.day, "f": s.followers} for s in snaps]
    if acc.provider == "youtube" and daily and len(series) < 2:     # YouTube Analytics gives 28 days of history on day one
        total, rebuilt = snaps[-1].followers, []
        for row in reversed(daily):
            rebuilt.append({"d": row["d"], "f": total})
            total -= row["gained"] - row["lost"]
        series = list(reversed(rebuilt))
    return series


async def summary(session, acc: SocialAccount) -> dict:
    snaps = await _snapshots(session, acc.id, 45)
    extra = json.loads(snaps[-1].extra) if snaps and snaps[-1].extra else {}
    series = _series(acc, snaps, extra.get("daily") or [])
    return {"id": acc.id, "provider": acc.provider, "name": acc.name, "username": acc.username, "status": acc.status,
            "error": acc.last_error if acc.status != "active" else None,
            "followers": snaps[-1].followers if snaps else 0, "delta7": _delta(series, 7),
            "last_sync": acc.last_sync_at.isoformat() if acc.last_sync_at else None}


async def analytics(session, acc: SocialAccount) -> dict:
    snaps = await _snapshots(session, acc.id, 90)
    last = snaps[-1] if snaps else None
    extra = json.loads(last.extra) if last and last.extra else {}
    daily, top = extra.get("daily") or [], extra.get("top") or []
    series = _series(acc, snaps, daily)
    d7, d30 = _delta(series, 7), _delta(series, 30)
    insights = []
    if d7 is None:
        insights.append({"k": "collecting"})
    else:
        base = series[-1]["f"] - d7
        insights.append({"k": "growth", "d7": d7, "d30": d30, "pct7": round(d7 * 100 / base, 2) if base > 0 else 0})
        if d7 <= 0:
            insights.append({"k": "stalled"})
    if len(daily) >= 14:
        by = {}
        for r in daily:
            by.setdefault(date.fromisoformat(r["d"]).weekday(), []).append(r["views"])
        best = max(by, key=lambda w: sum(by[w]) / len(by[w]))
        insights.append({"k": "best_day", "wd": best})
    total_views = sum(r["views"] for r in daily)
    if top and total_views > 0 and acc.provider == "youtube":
        insights.append({"k": "top_share", "pct": min(100, round(top[0]["value"] * 100 / total_views))})
    return {"account": await summary(session, acc), "followers": series, "views28": last.views if last else 0,
            "posts": last.posts if last else 0, "daily": [{"d": r["d"], "v": r["views"]} for r in daily],
            "top": top, "insights": insights}


async def sync_due() -> int:
    """Worker entry point: refresh every account that has not been read for MIN_SYNC_AGE_HOURS."""
    import asyncio
    limit = _now() - timedelta(hours=S.MIN_SYNC_AGE_HOURS)
    async with AsyncSessionLocal() as s:
        ids = [r[0] for r in (await s.execute(select(SocialAccount.id).where(
            SocialAccount.status == "active", (SocialAccount.last_sync_at == None) | (SocialAccount.last_sync_at < limit)  # noqa: E711
        ).limit(500))).all()]
    done = 0
    for aid in ids:
        try:
            async with AsyncSessionLocal() as s:
                acc = (await s.execute(select(SocialAccount).where(SocialAccount.id == aid))).scalar_one_or_none()
                if acc and await sync_account(s, acc):
                    done += 1
        except Exception as e:
            logger.warning(f"social sync failed for {aid}: {type(e).__name__}")
        await asyncio.sleep(1)                   # stay far below every provider's rate limit
    return done
