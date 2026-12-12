from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

fastapi_app = FastAPI(title="BoostGram")

import api as _api  # noqa: E402  (Mini App REST API)
_api.install(fastapi_app)

import api_social as _api_social  # noqa: E402  (connected social accounts, read-only analytics)
fastapi_app.include_router(_api_social.router)
import market.api as _market_api  # noqa: E402  (digital marketplace + Premium Seller + escrow)
fastapi_app.include_router(_market_api.router)
import spin.api as _spin_api  # noqa: E402  (Lucky Spin Wheel)
fastapi_app.include_router(_spin_api.router)


@fastapi_app.get("/", response_class=HTMLResponse)
async def index():
    try:
        with open("index.html", "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return """<!DOCTYPE html><html><body style="background:#0f172a;color:#fff;text-align:center;padding:100px;font-family:Arial"><h1>Boost Gram 🚀</h1><p>Bot is running</p></body></html>"""


@fastapi_app.get("/sitemap.xml", response_class=HTMLResponse)
async def sitemap():
    try:
        with open("sitemap.xml", "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'


@fastapi_app.get("/google8c808883d07580e1.html", response_class=HTMLResponse)
async def gverify():
    try:
        with open("google8c808883d07580e1.html", "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return "google-site-verification: google8c808883d07580e1.html"


@fastapi_app.get("/health")
async def health():
    return {"status": "ok", "ts": datetime.now(timezone.utc).isoformat()}


# ---------------------------------------------------------------------------------------------
# Channel-ad click tracker + legal pages
# ---------------------------------------------------------------------------------------------
import hashlib
import os
from fastapi import Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select, update

from config import BOT_USERNAME
from database import AdCampaign, AdPlacement, AsyncSessionLocal, redis_client

_BOT_UA = ("bot", "crawler", "spider", "preview", "facebookexternalhit", "slurp")


@fastapi_app.get("/r/{pid}")
async def ad_click(pid: str, request: Request, b: str = ""):
    """Every ad button points here: count one click per visitor per day, then redirect to the advertiser."""
    fallback = f"https://t.me/{BOT_USERNAME}"
    if len(pid) != 36:
        return RedirectResponse(fallback, status_code=302)
    async with AsyncSessionLocal() as s:
        row = (await s.execute(select(AdPlacement.status, AdCampaign.button_url, AdCampaign.button2_url, AdPlacement.campaign_id).join(
            AdCampaign, AdCampaign.id == AdPlacement.campaign_id).where(AdPlacement.id == pid))).first()
        if not row:
            return RedirectResponse(fallback, status_code=302)
        status, url, url2, camp_id = row
        if b == "2" and url2:
            url = url2
        ua = request.headers.get("user-agent", "")
        ip = (request.headers.get("x-forwarded-for", "") or (request.client.host if request.client else "")).split(",")[0].strip()
        if status == "posted" and not any(x in ua.lower() for x in _BOT_UA):
            who = hashlib.sha1(f"{ip}|{ua}".encode()).hexdigest()[:16]
            if await redis_client.set(f"clk:{pid}:{who}", "1", nx=True, ex=86400):
                from smart import fraud
                why = await fraud.check(camp_id, who, ua)                # bots, one visitor hammering, sudden bursts
                if why:
                    await fraud.record(camp_id, why)                     # redirected, but not counted or billed
                else:
                    await s.execute(update(AdPlacement).where(AdPlacement.id == pid).values(clicks=AdPlacement.clicks + 1))
                    await s.commit()
    return RedirectResponse(url, status_code=302)


@fastapi_app.get("/b/{slug}")
async def bio_page(slug: str):
    """Public link-in-bio page (opt-in by the owner)."""
    from fastapi.responses import HTMLResponse
    from social import bio as _bio
    from social.models import SocialBio, SocialLink
    if not (4 <= len(slug) <= 12) or not slug.isalnum():
        return HTMLResponse("<h3>Not found</h3>", status_code=404)
    async with AsyncSessionLocal() as sess:
        b = (await sess.execute(select(SocialBio).where(SocialBio.slug == slug))).scalar_one_or_none()
        if not b or not b.enabled:
            return HTMLResponse("<h3>Not found</h3>", status_code=404)
        rows = (await sess.execute(select(SocialLink).where(SocialLink.user_id == b.user_id).order_by(SocialLink.created_at).limit(20))).scalars().all()
    return HTMLResponse(_bio.render(b.title, rows), headers={"Cache-Control": "public, max-age=60", "X-Robots-Tag": "noindex"})


@fastapi_app.get("/go/{code}")
async def link_go(code: str, request: Request, s: str = "", g: str = ""):
    """Tracked link of an added channel / page: count one visit (unique per visitor per day) and redirect."""
    fallback = f"https://t.me/{BOT_USERNAME}"
    if not (4 <= len(code) <= 12) or not code.isalnum():
        return RedirectResponse(fallback, status_code=302)
    ua = request.headers.get("user-agent", "")
    if any(x in ua.lower() for x in _BOT_UA):                      # link previews / crawlers: redirect, do not count
        from social import links as _links
        async with AsyncSessionLocal() as sess:
            from social.models import SocialLink
            row = (await sess.execute(select(SocialLink.url).where(SocialLink.code == code))).first()
        return RedirectResponse(row[0] if row else fallback, status_code=302)
    ip = (request.headers.get("x-forwarded-for", "") or (request.client.host if request.client else "")).split(",")[0].strip()
    who = hashlib.sha1(f"{ip}|{ua}".encode()).hexdigest()[:16]
    first = bool(await redis_client.set(f"lnk:{code}:{who}", "1", nx=True, ex=86400))
    from social import links as _links
    url = await _links.record_click(code, s, first)
    if url and g == "sub" and "youtube.com/channel/" in url:       # YouTube's own "confirm subscribe" prompt (official parameter)
        url += ("&" if "?" in url else "?") + "sub_confirmation=1"
    r = RedirectResponse(url or fallback, status_code=302)
    r.headers["Referrer-Policy"] = "no-referrer"
    return r


def _page(name: str) -> HTMLResponse:
    path = os.path.join("webapp", f"{name}.html")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return HTMLResponse(f.read())
    except FileNotFoundError:
        return HTMLResponse(f"<h1>{name}</h1>", status_code=404)


@fastapi_app.get("/terms", response_class=HTMLResponse)
async def terms_page():
    return _page("terms")


@fastapi_app.get("/privacy", response_class=HTMLResponse)
async def privacy_page():
    return _page("privacy")


@fastapi_app.get("/portal", response_class=HTMLResponse)
async def portal_page():
    r = _page("portal")
    r.headers["Cache-Control"] = "no-store"
    r.headers["Referrer-Policy"] = "no-referrer"
    return r
