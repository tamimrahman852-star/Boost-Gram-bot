"""Link-in-bio: one public page with the owner's added links as buttons. Opt-in (the owner switches it on), no login for visitors,
every button goes through the tracked /go/<code> address with source "bio", so clicks show up in the link analytics."""
import html
import secrets
import string
from typing import Optional

from sqlalchemy import select

from config import BOT_USERNAME, PUBLIC_URL
from social.models import SocialBio, SocialLink

_ALPHA = string.ascii_lowercase + string.digits
_EMOJI = {"youtube": "▶️", "facebook": "📘", "instagram": "📸", "other": "🔗"}


def page_url(slug: str) -> str:
    return f"{PUBLIC_URL.rstrip('/')}/b/{slug}"


async def get(session, uid: int) -> Optional[SocialBio]:
    return (await session.execute(select(SocialBio).where(SocialBio.user_id == uid))).scalar_one_or_none()


async def save(session, uid: int, title: Optional[str], enabled: Optional[bool]) -> SocialBio:
    b = await get(session, uid)
    if not b:
        b = SocialBio(user_id=uid, slug="".join(secrets.choice(_ALPHA) for _ in range(8)), title="", enabled=1)
        session.add(b)
    if title is not None:
        b.title = " ".join(str(title).split())[:80]
    if enabled is not None:
        b.enabled = 1 if enabled else 0
    await session.commit()
    return b


def dto(b: Optional[SocialBio]) -> dict:
    if not b:
        return {"enabled": False, "title": "", "url": None}
    return {"enabled": bool(b.enabled), "title": b.title or "", "url": page_url(b.slug)}


def render(title: str, links: list) -> str:
    e = lambda v: html.escape(str(v), quote=True)     # noqa: E731
    btns = "".join(
        f'<a class="b" rel="nofollow noopener" href="{e(PUBLIC_URL.rstrip("/"))}/go/{e(l.code)}?s=bio"><span>{_EMOJI.get(l.provider, "🔗")}</span>{e(l.name)}</a>'
        for l in links)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{e(title or "Links")}</title><style>
:root{{--bg:#f6f7fb;--fg:#14161f;--card:#fff;--line:#e3e6ef;--acc:#e6a100}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0d0f16;--fg:#f2f3f8;--card:#171a24;--line:#262a38}}}}
*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:flex;justify-content:center;background:var(--bg);color:var(--fg);font:16px/1.4 system-ui,sans-serif}}
main{{width:100%;max-width:460px;padding:36px 18px}}h1{{font-size:22px;text-align:center;margin:0 0 22px}}
.b{{display:flex;align-items:center;gap:12px;padding:15px 18px;margin-bottom:12px;background:var(--card);border:1px solid var(--line);border-radius:14px;color:var(--fg);text-decoration:none;font-weight:600}}
.b span{{font-size:20px}}.b:active{{transform:scale(.98)}}footer{{text-align:center;margin-top:26px;font-size:12px;opacity:.6}}footer a{{color:inherit}}
</style></head><body><main><h1>{e(title or "Links")}</h1>{btns}<footer>Made with <a href="https://t.me/{e(BOT_USERNAME)}">@{e(BOT_USERNAME)}</a></footer></main></body></html>"""
