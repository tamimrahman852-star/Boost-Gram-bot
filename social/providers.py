"""Thin, read-only clients for the official YouTube (Google) and Meta Graph APIs. No scraping, no write scopes."""
import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

import aiohttp

from social import settings as S


class ProviderError(Exception):
    def __init__(self, message: str, reauth: bool = False):
        super().__init__(message)
        self.reauth = reauth


async def _req(method: str, url: str, *, params=None, data=None, headers=None) -> dict:
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
            async with s.request(method, url, params=params, data=data, headers=headers) as r:
                text = await r.text()
                try:
                    js = json.loads(text) if text else {}
                except ValueError:
                    js = {}
                if r.status >= 400:
                    err = js.get("error") if isinstance(js, dict) else None
                    msg = (err.get("message") if isinstance(err, dict) else err) or f"HTTP {r.status}"
                    code = err.get("code") if isinstance(err, dict) else None
                    reauth = r.status == 401 or code == 190 or (isinstance(err, str) and err in ("invalid_grant", "invalid_token"))
                    raise ProviderError(str(msg)[:200], reauth)
                return js if isinstance(js, dict) else {}
    except (aiohttp.ClientError, asyncio.TimeoutError):
        raise ProviderError("The provider could not be reached. Try again later.")


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ------------------------------------------------------------------------------------------------ Google / YouTube
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
YT = "https://www.googleapis.com/youtube/v3"
YTA = "https://youtubeanalytics.googleapis.com/v2/reports"
GOOGLE_SCOPES = ("https://www.googleapis.com/auth/youtube.readonly", "https://www.googleapis.com/auth/yt-analytics.readonly")


def google_auth_url(state: str) -> str:
    return GOOGLE_AUTH + "?" + urlencode({
        "client_id": S.GOOGLE_CLIENT_ID, "redirect_uri": S.redirect_uri("youtube"), "response_type": "code",
        "scope": " ".join(GOOGLE_SCOPES), "access_type": "offline", "prompt": "consent",
        "include_granted_scopes": "true", "state": state})


async def google_exchange(code: str) -> dict:
    return await _req("POST", GOOGLE_TOKEN, data={
        "code": code, "client_id": S.GOOGLE_CLIENT_ID, "client_secret": S.GOOGLE_CLIENT_SECRET,
        "redirect_uri": S.redirect_uri("youtube"), "grant_type": "authorization_code"})


async def google_refresh(refresh_token: str) -> dict:
    return await _req("POST", GOOGLE_TOKEN, data={
        "refresh_token": refresh_token, "client_id": S.GOOGLE_CLIENT_ID,
        "client_secret": S.GOOGLE_CLIENT_SECRET, "grant_type": "refresh_token"})


async def google_revoke(token: str) -> None:
    try:
        await _req("POST", GOOGLE_REVOKE, data={"token": token})
    except ProviderError:
        pass          # already revoked / expired: nothing left to do


async def youtube_channel(token: str) -> dict:
    js = await _req("GET", f"{YT}/channels", params={"part": "snippet,statistics", "mine": "true"}, headers=_bearer(token))
    items = js.get("items") or []
    if not items:
        raise ProviderError("This Google account has no YouTube channel.")
    c = items[0]
    st, sn = c.get("statistics") or {}, c.get("snippet") or {}
    return {"external_id": c["id"], "name": (sn.get("title") or "YouTube")[:255], "username": sn.get("customUrl"),
            "followers": int(st.get("subscriberCount") or 0), "views": int(st.get("viewCount") or 0),
            "posts": int(st.get("videoCount") or 0)}


async def youtube_overview(token: str, days: int = 28) -> dict:
    ch = await youtube_channel(token)
    end = date.today() - timedelta(days=1)
    common = {"ids": "channel==MINE", "startDate": (end - timedelta(days=days - 1)).isoformat(), "endDate": end.isoformat()}
    rep = await _req("GET", YTA, params={**common, "metrics": "views,estimatedMinutesWatched,subscribersGained,subscribersLost",
                                         "dimensions": "day", "sort": "day"}, headers=_bearer(token))
    daily = [{"d": r[0], "views": int(r[1]), "minutes": int(r[2]), "gained": int(r[3]), "lost": int(r[4])} for r in rep.get("rows") or []]
    top = []
    try:
        tr = await _req("GET", YTA, params={**common, "metrics": "views", "dimensions": "video", "sort": "-views", "maxResults": 5},
                        headers=_bearer(token))
        rows = tr.get("rows") or []
        titles = {}
        if rows:
            vj = await _req("GET", f"{YT}/videos", params={"part": "snippet", "id": ",".join(r[0] for r in rows)}, headers=_bearer(token))
            titles = {v["id"]: (v.get("snippet") or {}).get("title", "") for v in vj.get("items") or []}
        top = [{"id": r[0], "title": (titles.get(r[0]) or r[0])[:100], "value": int(r[1]), "url": f"https://youtu.be/{r[0]}"} for r in rows]
    except ProviderError:
        pass
    ch["views"] = sum(x["views"] for x in daily)         # views of the last 28 days (the lifetime total is not a growth metric)
    ch["daily"], ch["top"] = daily, top
    return ch


# ------------------------------------------------------------------------------------------------ Meta (Facebook Pages + Instagram)
META_SCOPES = ("pages_show_list", "pages_read_engagement", "read_insights", "instagram_basic", "instagram_manage_insights")


def _graph() -> str:
    return f"https://graph.facebook.com/{S.META_GRAPH_VERSION}"


def meta_auth_url(state: str) -> str:
    return f"https://www.facebook.com/{S.META_GRAPH_VERSION}/dialog/oauth?" + urlencode({
        "client_id": S.META_APP_ID, "redirect_uri": S.redirect_uri("meta"), "state": state,
        "scope": ",".join(META_SCOPES), "response_type": "code"})


async def meta_exchange(code: str) -> dict:
    short = await _req("GET", f"{_graph()}/oauth/access_token", params={
        "client_id": S.META_APP_ID, "client_secret": S.META_APP_SECRET, "redirect_uri": S.redirect_uri("meta"), "code": code})
    return await _req("GET", f"{_graph()}/oauth/access_token", params={
        "grant_type": "fb_exchange_token", "client_id": S.META_APP_ID, "client_secret": S.META_APP_SECRET,
        "fb_exchange_token": short.get("access_token", "")})


async def meta_accounts(user_token: str) -> tuple:
    """-> (meta user id, [account dicts]). Page tokens derived from a long-lived user token do not expire."""
    me = await _req("GET", f"{_graph()}/me", params={"fields": "id", "access_token": user_token})
    pages = await _req("GET", f"{_graph()}/me/accounts", params={
        "fields": "id,name,username,followers_count,fan_count,access_token,"
                  "instagram_business_account{id,username,name,followers_count,media_count}",
        "limit": 25, "access_token": user_token})
    out = []
    for p in pages.get("data") or []:
        if not p.get("access_token"):
            continue
        out.append({"provider": "facebook", "external_id": p["id"], "name": (p.get("name") or "Page")[:255], "username": p.get("username"),
                    "followers": int(p.get("followers_count") or p.get("fan_count") or 0), "token": p["access_token"]})
        ig = p.get("instagram_business_account")
        if ig and ig.get("id"):
            out.append({"provider": "instagram", "external_id": ig["id"], "name": (ig.get("name") or ig.get("username") or "Instagram")[:255],
                        "username": ig.get("username"), "followers": int(ig.get("followers_count") or 0), "token": p["access_token"]})
    return str(me.get("id", "")), out


async def facebook_overview(page_id: str, token: str) -> dict:
    js = await _req("GET", f"{_graph()}/{page_id}", params={"fields": "name,username,followers_count,fan_count", "access_token": token})
    top = []
    try:
        pj = await _req("GET", f"{_graph()}/{page_id}/published_posts", params={
            "fields": "message,permalink_url,reactions.summary(true).limit(0),comments.summary(true).limit(0),shares",
            "limit": 10, "access_token": token})
        posts = []
        for p in pj.get("data") or []:
            score = (((p.get("reactions") or {}).get("summary") or {}).get("total_count") or 0) \
                + (((p.get("comments") or {}).get("summary") or {}).get("total_count") or 0) + ((p.get("shares") or {}).get("count") or 0)
            posts.append({"id": p["id"], "title": (p.get("message") or "(no text)")[:100], "value": int(score), "url": p.get("permalink_url")})
        top = sorted(posts, key=lambda x: -x["value"])[:5]
    except ProviderError:
        pass
    return {"name": js.get("name"), "username": js.get("username"), "followers": int(js.get("followers_count") or js.get("fan_count") or 0),
            "views": 0, "posts": 0, "daily": [], "top": top}


async def instagram_overview(ig_id: str, token: str) -> dict:
    js = await _req("GET", f"{_graph()}/{ig_id}", params={"fields": "username,name,followers_count,media_count", "access_token": token})
    reach, top = 0, []
    try:
        now = datetime.now(timezone.utc)
        ij = await _req("GET", f"{_graph()}/{ig_id}/insights", params={
            "metric": "reach", "period": "day", "since": int((now - timedelta(days=28)).timestamp()),
            "until": int(now.timestamp()), "access_token": token})
        reach = sum(int(v.get("value") or 0) for d in ij.get("data") or [] for v in d.get("values") or [])
    except ProviderError:
        pass
    try:
        mj = await _req("GET", f"{_graph()}/{ig_id}/media", params={
            "fields": "caption,permalink,like_count,comments_count", "limit": 10, "access_token": token})
        posts = [{"id": m["id"], "title": (m.get("caption") or "(no caption)")[:100],
                  "value": int(m.get("like_count") or 0) + int(m.get("comments_count") or 0), "url": m.get("permalink")} for m in mj.get("data") or []]
        top = sorted(posts, key=lambda x: -x["value"])[:5]
    except ProviderError:
        pass
    return {"name": js.get("name") or js.get("username"), "username": js.get("username"), "followers": int(js.get("followers_count") or 0),
            "views": reach, "posts": int(js.get("media_count") or 0), "daily": [], "top": top}


async def overview(provider: str, external_id: str, token: str) -> dict:
    if provider == "youtube":
        return await youtube_overview(token)
    if provider == "facebook":
        return await facebook_overview(external_id, token)
    if provider == "instagram":
        return await instagram_overview(external_id, token)
    raise ProviderError("Unknown provider")
