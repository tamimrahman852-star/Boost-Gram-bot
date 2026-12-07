"""Mini App API for connected social accounts (read-only analytics). Mounted from web.py."""
import base64
import hashlib
import hmac
import html
import json

from fastapi import APIRouter, Body, Depends, Form
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import select

from api import ApiError, Ctx, auth
from config import BOT_USERNAME, PUBLIC_URL, logger
from database import AsyncSessionLocal, redis_client
from social import links, providers, service, settings as S
from social import bio
from social.models import SocialAccount, SocialLink

router = APIRouter(prefix="/api/social")

PROVIDER_LABELS = {"youtube": "YouTube", "meta": "Facebook + Instagram"}


async def _own(ctx: Ctx, aid: str) -> SocialAccount:
    acc = (await ctx.session.execute(select(SocialAccount).where(SocialAccount.id == aid, SocialAccount.user_id == ctx.uid))).scalar_one_or_none()
    if not acc:
        raise ctx.err("not_found", "পাওয়া যায়নি।", "Not found", 404)
    return acc


@router.get("/accounts")
async def accounts(ctx: Ctx = Depends(auth)):
    rows = (await ctx.session.execute(select(SocialAccount).where(SocialAccount.user_id == ctx.uid)
                                      .order_by(SocialAccount.created_at))).scalars().all() if S.SOCIAL_ENABLED else []
    return {"enabled": S.SOCIAL_ENABLED, "links_enabled": S.LINKS_ENABLED, "yt_stats": bool(S.YOUTUBE_API_KEY), "max": S.MAX_ACCOUNTS_PER_USER,
            "providers": [{"id": p, "label": PROVIDER_LABELS[p], "enabled": S.provider_enabled(p)} for p in S.PROVIDERS],
            "items": [await service.summary(ctx.session, a) for a in rows]}


# ------------------------------------------------------------------------------------------------ link mode (paste a public link)
async def _own_link(ctx: Ctx, lid: str) -> SocialLink:
    l = (await ctx.session.execute(select(SocialLink).where(SocialLink.id == lid, SocialLink.user_id == ctx.uid))).scalar_one_or_none()
    if not l:
        raise ctx.err("not_found", "পাওয়া যায়নি।", "Not found", 404)
    return l


def _links_on(ctx: Ctx):
    if not S.LINKS_ENABLED:
        raise ctx.err("disabled", "❌ এই সুবিধা এখনো চালু হয়নি।", "❌ This feature is not available yet.", 403)


@router.get("/links")
async def links_list(ctx: Ctx = Depends(auth)):
    _links_on(ctx)
    rows = (await ctx.session.execute(select(SocialLink).where(SocialLink.user_id == ctx.uid).order_by(SocialLink.created_at.desc()))).scalars().all()
    return {"max": S.MAX_LINKS_PER_USER, "items": [await links.summary(ctx.session, l) for l in rows]}


@router.post("/links")
async def links_add(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    _links_on(ctx)
    key = f"soc:ladd:{ctx.uid}"
    n = await redis_client.incr(key)
    if n == 1:
        await redis_client.expire(key, 600)
    if n > 20:
        raise ctx.err("cooldown", "⏳ একটু পরে চেষ্টা করুন।", "⏳ Try again in a few minutes.", 429)
    try:
        l = await links.add_link(ctx.session, ctx.uid, str(body.get("url", "")))
    except providers.ProviderError as e:
        raise ctx.err("bad_link", f"❌ {e}", f"❌ {e}", 400)
    return await links.summary(ctx.session, l)


@router.get("/links/{lid}/analytics")
async def links_analytics(lid: str, days: int = 30, ctx: Ctx = Depends(auth)):
    _links_on(ctx)
    return await links.analytics(ctx.session, await _own_link(ctx, lid), max(7, min(90, days)))


@router.post("/links/{lid}/refresh")
async def links_refresh(lid: str, ctx: Ctx = Depends(auth)):
    _links_on(ctx)
    l = await _own_link(ctx, lid)
    if not await redis_client.set(f"soc:lrf:{lid}", "1", nx=True, ex=S.MANUAL_REFRESH_COOLDOWN):
        raise ctx.err("cooldown", "⏳ কিছুক্ষণ পর আবার রিফ্রেশ করুন।", "⏳ Please wait a few minutes before refreshing again.", 429)
    ok = await links.sync_link(ctx.session, l)
    return {"ok": ok, **(await links.analytics(ctx.session, l))}


@router.post("/links/{lid}/remove")
async def links_remove(lid: str, ctx: Ctx = Depends(auth)):
    _links_on(ctx)
    await links.remove_link(ctx.session, await _own_link(ctx, lid))
    return {"ok": True}


@router.get("/bio")
async def bio_get(ctx: Ctx = Depends(auth)):
    _links_on(ctx)
    return bio.dto(await bio.get(ctx.session, ctx.uid))


@router.post("/bio")
async def bio_set(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    _links_on(ctx)
    en = body.get("enabled")
    return bio.dto(await bio.save(ctx.session, ctx.uid, body.get("title"), None if en is None else bool(en)))


@router.post("/connect")
async def connect(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    provider = str(body.get("provider", ""))
    if provider not in S.PROVIDERS or not S.provider_enabled(provider):
        raise ctx.err("disabled", "❌ এই সংযোগটি এখনো চালু হয়নি।", "❌ This connection is not available yet.", 403)
    key = f"soc:conn:{ctx.uid}"
    n = await redis_client.incr(key)
    if n == 1:
        await redis_client.expire(key, 600)
    if n > 10:
        raise ctx.err("cooldown", "⏳ একটু পরে চেষ্টা করুন।", "⏳ Try again in a few minutes.", 429)
    state = await service.make_state(ctx.uid, provider)
    return {"url": providers.google_auth_url(state) if provider == "youtube" else providers.meta_auth_url(state)}


def _page(ok: bool, text: str) -> HTMLResponse:
    icon, title = ("✅", "Connected") if ok else ("⚠️", "Not connected")
    body = (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{title}</title>"
            "<body style='margin:0;display:grid;place-items:center;min-height:100vh;background:#0b0e1a;color:#fff;font-family:system-ui,sans-serif;text-align:center'>"
            f"<div style='padding:24px;max-width:380px'><div style='font-size:54px'>{icon}</div><h2>{title}</h2><p style='opacity:.8'>{html.escape(text)}</p>"
            f"<a href='https://t.me/{html.escape(BOT_USERNAME)}' style='display:inline-block;margin-top:14px;padding:12px 22px;border-radius:12px;background:#7c5cff;color:#fff;text-decoration:none'>Back to Telegram</a></div>")
    r = HTMLResponse(body)
    r.headers["Cache-Control"] = "no-store"
    r.headers["Referrer-Policy"] = "no-referrer"          # the OAuth code is in this page's URL
    return r


@router.get("/callback/{provider}", response_class=HTMLResponse)
async def callback(provider: str, code: str = "", state: str = "", error: str = ""):
    if provider not in S.PROVIDERS or not S.provider_enabled(provider):
        return _page(False, "This connection is not available.")
    st = await service.read_state(state)
    if not st or st[1] != provider:
        return _page(False, "This link expired. Open the app and tap Connect again.")
    if error or not code:
        return _page(False, "The connection was cancelled. Nothing was saved.")
    try:
        async with AsyncSessionLocal() as session:
            n = await service.connect_with_code(session, st[0], provider, code)
    except providers.ProviderError as e:
        return _page(False, str(e))
    except Exception as e:
        logger.warning(f"social callback failed: {type(e).__name__}")
        return _page(False, "Something went wrong. Please try again.")
    return _page(True, f"{n} account(s) connected. You can close this page and return to the app.")


@router.get("/accounts/{aid}/analytics")
async def account_analytics(aid: str, ctx: Ctx = Depends(auth)):
    return await service.analytics(ctx.session, await _own(ctx, aid))


@router.post("/accounts/{aid}/refresh")
async def account_refresh(aid: str, ctx: Ctx = Depends(auth)):
    acc = await _own(ctx, aid)
    if not await redis_client.set(f"soc:rf:{aid}", "1", nx=True, ex=S.MANUAL_REFRESH_COOLDOWN):
        raise ctx.err("cooldown", "⏳ কিছুক্ষণ পর আবার রিফ্রেশ করুন।", "⏳ Please wait a few minutes before refreshing again.", 429)
    ok = await service.sync_account(ctx.session, acc)
    return {"ok": ok, **(await service.analytics(ctx.session, acc))}


@router.post("/accounts/{aid}/disconnect")
async def account_disconnect(aid: str, ctx: Ctx = Depends(auth)):
    await service.disconnect(ctx.session, await _own(ctx, aid))
    return {"ok": True}


# ---- Meta requires a data-deletion callback (Facebook Login settings). Telegram ToS 4.2 asks for the same capability.
def _signed_request(sr: str) -> dict:
    sig_b64, payload_b64 = sr.split(".", 1)
    pad = lambda s: s + "=" * (-len(s) % 4)       # noqa: E731
    expected = hmac.new(S.META_APP_SECRET.encode(), payload_b64.encode(), hashlib.sha256).digest()
    if not S.META_APP_SECRET or not hmac.compare_digest(base64.urlsafe_b64decode(pad(sig_b64)), expected):
        raise ValueError("bad signature")
    return json.loads(base64.urlsafe_b64decode(pad(payload_b64)))


async def _meta_delete(signed_request: str):
    try:
        uid = str(_signed_request(signed_request).get("user_id", ""))
    except Exception:
        return JSONResponse({"error": "invalid"}, status_code=400)
    async with AsyncSessionLocal() as s:
        await service.delete_meta_user(s, uid)
    code = hashlib.sha256(f"del:{uid}".encode()).hexdigest()[:16]
    return {"url": f"{PUBLIC_URL}/api/social/deletion-status?code={code}", "confirmation_code": code}


@router.post("/meta/data-deletion")
async def meta_data_deletion(signed_request: str = Form(...)):
    return await _meta_delete(signed_request)


@router.post("/meta/deauthorize")
async def meta_deauthorize(signed_request: str = Form(...)):
    return await _meta_delete(signed_request)


@router.get("/deletion-status", response_class=HTMLResponse)
async def deletion_status(code: str = ""):
    return HTMLResponse("<!doctype html><meta charset=utf-8><body style='font-family:system-ui;padding:24px'>"
                        f"<h3>Data deletion</h3><p>Your connected Facebook / Instagram data was deleted. Reference: {html.escape(code[:32])}</p>")
