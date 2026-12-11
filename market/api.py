"""Mini App API for the marketplace (mounted from web.py). Prices are always computed here; the client only names a plan or a product."""
from fastapi import APIRouter, Body, Depends, File, Response, UploadFile
from sqlalchemy import func, select

from api import Ctx, auth, get_bot
from config import ADMIN_IDS, logger
from database import User
from market import cfg, legal, media as mmedia, pricing, service as svc
from market.models import MkAdminAudit, MkEvent, MkMedia, MkOrder, MkProduct

router = APIRouter(prefix="/api/market")


def _err(ctx: Ctx, e: "svc.MarketError", status: int = 400):
    return ctx.err(e.code, e.bn, e.en, status)


def _admin(ctx: Ctx):
    if ctx.uid not in ADMIN_IDS:
        raise ctx.err("forbidden", "অনুমতি নেই।", "Not allowed", 403)


def _media_dto(m: MkMedia) -> dict:
    return {"id": m.id, "kind": m.kind, "url": mmedia.url(m.id)}


def _prod(p: MkProduct, uid: int, full: bool = False, media=None) -> dict:
    media = media or []
    d = {"id": p.id, "title": p.title, "category": p.category, "price": p.price_stars, "sales": p.sales, "mine": p.seller_id == uid, "status": p.status,
         "description": p.description if full else p.description[:140], "product_url": p.product_url or "", "demo_url": p.demo_url or "",
         "thumb": next((mmedia.url(m.id) for m in media if m.kind == "image"), None), "has_video": any(m.kind == "video" for m in media)}
    if full:
        d["media"] = [_media_dto(m) for m in sorted(media, key=lambda m: (m.kind != "image", m.created_at))]
    if p.seller_id == uid:
        d.update({"delivery_notes": p.delivery_notes, "delivery_ref": p.delivery_ref, "description": p.description})
    return d


def _order(o: MkOrder, uid: int) -> dict:
    buyer = o.buyer_id == uid
    acts = []
    if buyer and o.status == "DELIVERED":
        acts.append("confirm")
    if buyer and o.status in ("IN_ESCROW", "DELIVERED"):
        acts.append("dispute")
    if o.seller_id == uid and o.status == "IN_ESCROW":
        acts.append("deliver")
    d = {"id": o.id, "title": o.title_snap, "status": o.status, "gross": o.gross_stars, "role": "buyer" if buyer else "seller", "actions": acts,
         "created_at": o.created_at.isoformat(), "release_at": o.release_at.isoformat() if o.release_at else None, "dispute_reason": o.dispute_reason,
         "has_file": (o.delivery_ref or "").startswith(("doc:", "photo:", "video:", "audio:"))}
    if not buyer:
        d["my_share"] = o.seller_stars
    if buyer and o.status in ("DELIVERED", "COMPLETED", "DISPUTED"):
        d["delivery_text"] = o.delivery_text
        d["delivery_link"] = o.delivery_ref if (o.delivery_ref or "").startswith("http") else ""
    return d


async def _invoice(title: str, desc: str, payload: str, amount: int) -> str:
    from aiogram.types import LabeledPrice
    return await get_bot().create_invoice_link(title=title[:32], description=(desc or title)[:255], payload=payload, provider_token="", currency="XTR",
                                               prices=[LabeledPrice(label=title[:30], amount=amount)])


@router.get("/home")
async def home(ctx: Ctx = Depends(auth)):
    sub = await svc.active_sub(ctx.session, ctx.uid)
    out = {"admin": ctx.uid in ADMIN_IDS, "categories": list(svc.CATEGORIES), "balance": await svc.seller_balance(ctx.session, ctx.uid),
           "premium": {"active": bool(sub), "until": svc.aware(sub.expires_at).isoformat() if sub else None, "plan": sub.plan if sub else None}}
    for plan in pricing.PLANS:
        q = await pricing.quote(ctx.session, ctx.uid, plan)
        out[plan] = {"price": q["price"], "list_price": q["list_price"], "discount_pct": q["discount_pct"], "rule": q["discount_rule"], "days": q["days"]}
    return out


@router.get("/legal")
async def legal_text(ctx: Ctx = Depends(auth)):
    return {"terms": legal.sections("terms", ctx.lang), "privacy": legal.sections("privacy", ctx.lang)}


@router.get("/products")
async def products(category: str = "", q: str = "", page: int = 0, ctx: Ctx = Depends(auth)):
    page = max(0, min(page, 200))
    items = await svc.visible_products(ctx.session, category, q.strip(), limit=21, offset=page * 20)
    mm = await svc.media_for(ctx.session, [p.id for p in items[:20]])
    return {"items": [_prod(p, ctx.uid, media=mm.get(p.id)) for p in items[:20]], "more": len(items) > 20}


@router.get("/products/{pid}")
async def product(pid: str, ctx: Ctx = Depends(auth)):
    p = await ctx.session.get(MkProduct, pid)
    if not p or (p.seller_id != ctx.uid and (p.status != "active" or not await svc.is_premium(ctx.session, p.seller_id))):
        raise ctx.err("not_found", "পণ্য পাওয়া যায়নি।", "Product not found", 404)
    return _prod(p, ctx.uid, full=True, media=(await svc.media_for(ctx.session, [p.id])).get(p.id))


@router.get("/my/products")
async def my_products(ctx: Ctx = Depends(auth)):
    rows = (await ctx.session.execute(select(MkProduct).where(MkProduct.seller_id == ctx.uid, MkProduct.status != "removed").order_by(MkProduct.created_at.desc()).limit(100))).scalars().all()
    mm = await svc.media_for(ctx.session, [p.id for p in rows])
    return {"items": [_prod(p, ctx.uid, full=True, media=mm.get(p.id)) for p in rows]}


@router.post("/media")
async def upload_media(file: UploadFile = File(...), ctx: Ctx = Depends(auth)):
    """One preview file (image up to 5 MB or MP4/MOV video up to 20 MB). Premium sellers only; attached to a product when it is saved."""
    from datetime import timedelta
    from sqlalchemy import func as _f
    from database import redis_client
    if not await svc.is_premium(ctx.session, ctx.uid):
        raise ctx.err("not_premium", "শুধু সক্রিয় প্রিমিয়াম সেলার আপলোড করতে পারেন।", "Only active Premium Sellers can upload.", 403)
    data = await file.read(mmedia.VIDEO_MAX_BYTES + 1)
    kind = mmedia.sniff(data)
    limit = mmedia.VIDEO_MAX_BYTES if kind == "video" else mmedia.IMAGE_MAX_BYTES
    if not kind or not data or len(data) > limit:
        raise ctx.err("bad_file", f"ফাইল অসমর্থিত বা বড় (ছবি ৫MB, ভিডিও ২০MB পর্যন্ত)।", "Unsupported or too large (images up to 5 MB: JPG/PNG/WebP; video up to 20 MB: MP4/MOV).")
    day = f"mkup:{ctx.uid}"
    n = await redis_client.incr(day)
    if n == 1:
        await redis_client.expire(day, 86400)
    pending = await ctx.session.scalar(select(_f.count(MkMedia.id)).where(MkMedia.seller_id == ctx.uid, MkMedia.product_id == None))     # noqa: E711
    if n > 40 or pending >= 8:
        raise ctx.err("limit", "অনেক বেশি আপলোড। কিছুক্ষণ পর চেষ্টা করুন।", "Too many uploads. Save your product or try again later.", 429)
    try:
        fid, tk = await mmedia.store(get_bot(), ctx.uid, data, kind)
    except svc.MarketError as e:
        raise _err(ctx, e)
    m = MkMedia(seller_id=ctx.uid, kind=kind, tg_file_id=fid, tg_kind=tk, size=len(data))
    ctx.session.add(m)
    await ctx.session.commit()
    return _media_dto(m)


@router.get("/media/{mid}")
async def media_file(mid: str, e: int = 0, s: str = ""):
    """Streams a preview file from Telegram. Access = a signed, expiring link that only product screens hand out (no login header on <img>/<video>)."""
    if not mmedia.verify(mid, e, s):
        return Response(status_code=403)
    from database import AsyncSessionLocal
    async with AsyncSessionLocal() as session:
        m = await session.get(MkMedia, mid)
    if not m:
        return Response(status_code=404)
    try:
        data = await mmedia.fetch(get_bot(), m.tg_file_id)
    except Exception:
        return Response(status_code=502)
    return Response(content=data, media_type="video/mp4" if m.kind == "video" else "image/jpeg", headers={"Cache-Control": "private, max-age=21600", "X-Content-Type-Options": "nosniff"})


@router.post("/products")
async def create_product(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    try:
        p = await svc.create_product(ctx.session, ctx.uid, body)
        await ctx.session.commit()
    except svc.MarketError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    return _prod(p, ctx.uid, full=True, media=(await svc.media_for(ctx.session, [p.id])).get(p.id))


@router.post("/products/{pid}")
async def update_product(pid: str, body: dict = Body(...), ctx: Ctx = Depends(auth)):
    try:
        p = await svc.update_product(ctx.session, ctx.uid, pid, body)
        await ctx.session.commit()
    except svc.MarketError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    return _prod(p, ctx.uid, full=True, media=(await svc.media_for(ctx.session, [p.id])).get(p.id))


@router.post("/products/{pid}/status")
async def product_status(pid: str, body: dict = Body(...), ctx: Ctx = Depends(auth)):
    try:
        p = await svc.set_product_status(ctx.session, ctx.uid, pid, str(body.get("status")), admin=ctx.uid in ADMIN_IDS)
        await ctx.session.commit()
    except svc.MarketError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    return _prod(p, ctx.uid, full=True)


@router.post("/products/{pid}/buy")
async def buy(pid: str, ctx: Ctx = Depends(auth)):
    try:
        o = await svc.create_order(ctx.session, ctx.uid, pid)
        await ctx.session.commit()
    except svc.MarketError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    p = await ctx.session.get(MkProduct, pid)
    link = await _invoice(p.title, p.description, f"mkt:o:{o.id}", o.gross_stars)
    return {"link": link, "order_id": o.id, "price": o.gross_stars}


@router.post("/premium/buy")
async def buy_premium(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    plan = str(body.get("plan"))
    if plan not in pricing.PLANS:
        raise ctx.err("invalid", "ভুল প্ল্যান।", "Unknown plan")
    sub = await svc.create_sub_intent(ctx.session, ctx.uid, plan)
    await ctx.session.commit()
    link = await _invoice("Premium Seller · " + plan.capitalize(), "Permission to list digital products.", f"mkt:s:{sub.id}", sub.price_stars)
    return {"link": link, "price": sub.price_stars}


@router.get("/orders")
async def orders(role: str = "b", ctx: Ctx = Depends(auth)):
    col = MkOrder.buyer_id if role == "b" else MkOrder.seller_id
    rows = (await ctx.session.execute(select(MkOrder).where(col == ctx.uid, MkOrder.status != "PENDING_PAYMENT").order_by(MkOrder.created_at.desc()).limit(50))).scalars().all()
    return {"items": [_order(o, ctx.uid) for o in rows]}


async def _mine(ctx: Ctx, oid: str) -> MkOrder:
    o = await ctx.session.get(MkOrder, oid)
    if not o or ctx.uid not in (o.buyer_id, o.seller_id):
        raise ctx.err("not_found", "অর্ডার পাওয়া যায়নি।", "Order not found", 404)
    return o


@router.get("/orders/{oid}")
async def order(oid: str, ctx: Ctx = Depends(auth)):
    return _order(await _mine(ctx, oid), ctx.uid)


@router.post("/orders/{oid}/deliver")
async def deliver(oid: str, body: dict = Body(...), ctx: Ctx = Depends(auth)):
    from market import handlers as H
    try:
        o = await svc.deliver(ctx.session, oid, ctx.uid, str(body.get("text") or ""), str(body.get("link") or ""))
        await ctx.session.commit()
    except svc.MarketError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    await H.send_delivery_to_buyer(get_bot(), o, (await ctx.session.execute(select(User.language).where(User.id == o.buyer_id))).scalar() or "en")
    return _order(o, ctx.uid)


@router.post("/orders/{oid}/confirm")
async def confirm(oid: str, ctx: Ctx = Depends(auth)):
    from market import handlers as H
    try:
        o, new = await svc.confirm(ctx.session, oid, ctx.uid)
        await ctx.session.commit()
    except svc.MarketError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    if new:
        await H._notify(get_bot(), o.seller_id, f"✅ Order completed: {o.title_snap}\n+{o.seller_stars:,}⭐ added to your balance.")
    return _order(o, ctx.uid)


@router.post("/orders/{oid}/dispute")
async def dispute(oid: str, body: dict = Body(...), ctx: Ctx = Depends(auth)):
    from aiogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb
    from market import handlers as H
    try:
        o = await svc.raise_dispute(ctx.session, oid, ctx.uid, str(body.get("reason") or ""))
        await ctx.session.commit()
    except svc.MarketError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    bot = get_bot()
    await H._notify(bot, o.seller_id, f"⚠️ A dispute was opened on your order #{o.id[:8]}.")
    for aid in ADMIN_IDS:
        await H._notify(bot, aid, f"⚖️ <b>New dispute</b> #{o.id[:8]} · {o.gross_stars}⭐\n{H.esc(o.dispute_reason)}",
                        Kb(inline_keyboard=[[Btn(text="💸 Release to seller", callback_data=f"mk:rs:R:{o.id}"), Btn(text="↩️ Refund buyer", callback_data=f"mk:rs:F:{o.id}")]]))
    return _order(o, ctx.uid)


# ------------------------------------------------------------------------------------------------ admin
@router.get("/admin/config")
async def admin_config(ctx: Ctx = Depends(auth)):
    _admin(ctx)
    return {"values": await cfg.all_values(ctx.session), "keys": {k: {"kind": v[1], "min": v[2], "max": v[3]} for k, v in cfg.SPEC.items()}}


@router.post("/admin/config")
async def admin_set(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    _admin(ctx)
    try:
        old, new = await cfg.set_value(ctx.session, str(body.get("key")), str(body.get("value", "")), ctx.uid)
        await ctx.session.commit()
    except cfg.CfgError as e:
        await ctx.session.rollback()
        raise ctx.err("invalid", str(e), str(e))
    return {"old": old, "new": new}


@router.get("/admin/disputes")
async def admin_disputes(ctx: Ctx = Depends(auth)):
    _admin(ctx)
    rows = (await ctx.session.execute(select(MkOrder).where(MkOrder.status == "DISPUTED").order_by(MkOrder.created_at).limit(50))).scalars().all()
    return {"items": [{"id": o.id, "title": o.title_snap, "gross": o.gross_stars, "buyer": o.buyer_id, "seller": o.seller_id, "reason": o.dispute_reason,
                       "delivery_text": o.delivery_text, "delivery_link": o.delivery_ref if (o.delivery_ref or "").startswith("http") else ""} for o in rows]}


@router.post("/admin/resolve")
async def admin_resolve(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    _admin(ctx)
    from market.admin_ops import resolve_dispute
    try:
        o = await resolve_dispute(ctx.session, get_bot(), str(body.get("order_id")), str(body.get("action")), ctx.uid)
    except svc.MarketError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    except Exception as e:
        await ctx.session.rollback()
        logger.exception("resolve failed")
        raise ctx.err("failed", f"সমাধান করা যায়নি: {type(e).__name__}", f"Could not resolve: {type(e).__name__}")
    return {"id": o.id, "status": o.status}


@router.get("/admin/events")
async def admin_events(ctx: Ctx = Depends(auth)):
    _admin(ctx)
    ev = (await ctx.session.execute(select(MkEvent).order_by(MkEvent.created_at.desc()).limit(40))).scalars().all()
    au = (await ctx.session.execute(select(MkAdminAudit).order_by(MkAdminAudit.created_at.desc()).limit(20))).scalars().all()
    return {"events": [{"at": e.created_at.isoformat(), "kind": e.kind, "entity": f"{e.entity}:{e.entity_id[:8]}", "actor": e.actor_id} for e in ev],
            "audit": [{"at": a.created_at.isoformat(), "key": a.key, "old": a.old_value, "new": a.new_value, "by": a.changed_by} for a in au]}
