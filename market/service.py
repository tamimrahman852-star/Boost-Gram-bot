"""Marketplace business logic. Every state change: row lock -> check allowed transition -> write -> event log, in ONE transaction.
Repeating a step (double tap, webhook retry) is harmless: it returns the current state instead of acting twice."""
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from sqlalchemy import func, select

from market import cfg, escrow, pricing
from market.events import log_event
from market.models import MkAttribution, MkLedger, MkMedia, MkOrder, MkProduct, MkSubscription

CATEGORIES = ("templates", "software", "ebooks", "courses", "graphics", "audio", "video", "bots", "other")


class MarketError(Exception):
    def __init__(self, code: str, en: str, bn: str = ""):
        super().__init__(en)
        self.code, self.en, self.bn = code, en, bn or en


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(d: Optional[datetime]) -> Optional[datetime]:
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------------------------------------ premium subscription
async def active_sub(session, uid: int, now: Optional[datetime] = None) -> Optional[MkSubscription]:
    now = now or utcnow()
    rows = (await session.execute(select(MkSubscription).where(MkSubscription.user_id == uid, MkSubscription.status == "active")
                                  .order_by(MkSubscription.expires_at.desc()))).scalars().all()
    return next((r for r in rows if aware(r.expires_at) > now), None)


async def is_premium(session, uid: int) -> bool:
    return await active_sub(session, uid) is not None


async def create_sub_intent(session, uid: int, plan: str) -> MkSubscription:
    q = await pricing.quote(session, uid, plan)             # price is decided here, never by the client
    s = MkSubscription(user_id=uid, plan=plan, status="pending", list_price=q["list_price"], discount_pct=q["discount_pct"],
                       discount_rule=q["discount_rule"][:80], price_stars=q["price"])
    session.add(s)
    await session.flush()
    await log_event(session, "SUB_INVOICE_CREATED", uid, "subscription", s.id, {"plan": plan, "price": q["price"], "discount_pct": q["discount_pct"], "rule": q["discount_rule"]})
    return s


async def check_sub_payable(session, sub_id: str, uid: int, amount: int) -> MkSubscription:
    s = await session.get(MkSubscription, sub_id)
    if not s or s.user_id != uid or s.status != "pending" or s.price_stars != amount:
        raise MarketError("bad_payment", "This invoice is no longer valid. Please start again.", "এই ইনভয়েস আর বৈধ নয়। আবার শুরু করুন।")
    return s


async def activate_sub(session, sub_id: str, uid: int, charge_id: str, amount: int) -> Tuple[MkSubscription, bool]:
    """Returns (subscription, newly_activated). Idempotent on the Telegram charge id."""
    s = (await session.execute(select(MkSubscription).where(MkSubscription.id == sub_id).with_for_update())).scalar_one_or_none()
    if not s or s.user_id != uid:
        raise MarketError("not_found", "Subscription not found")
    if s.charge_id == charge_id:
        return s, False
    if s.status != "pending" or s.price_stars != amount:
        raise MarketError("bad_state", "Subscription is not payable")
    now = utcnow()
    cur = await active_sub(session, uid, now)
    start = max(now, aware(cur.expires_at)) if cur else now      # renewing early extends, never wastes paid time
    s.status, s.charge_id, s.starts_at = "active", charge_id, start
    s.expires_at = start + timedelta(days=pricing.PLANS[s.plan][1])
    await log_event(session, "SUB_RENEWED" if cur else "SUB_PURCHASED", uid, "subscription", s.id,
                    {"plan": s.plan, "paid": amount, "list": s.list_price, "discount_pct": s.discount_pct, "rule": s.discount_rule, "expires": s.expires_at.isoformat()})
    return s, True


async def grant_sub(session, uid: int, plan_or_days: str, admin_id: int, note: str = "") -> MkSubscription:
    """Admin gift: an active Premium Seller period with NO payment (Telegram Stars invoices cannot be 0). Extends an existing period.
    Stored with price 0 and rule 'admin_grant' so accounting and reports can tell it apart from paid periods."""
    key = (plan_or_days or "").strip().lower()
    if key in pricing.PLANS:
        days, plan = pricing.PLANS[key][1], key
    elif key.isdigit() and 1 <= int(key) <= 730:
        days = int(key)
        plan = "monthly" if days <= 31 else "yearly"
    else:
        raise MarketError("invalid", "Use monthly, yearly or a number of days (1-730).")
    now = utcnow()
    cur = await active_sub(session, uid, now)
    start = max(now, aware(cur.expires_at)) if cur else now
    c = await cfg.all_values(session)
    s = MkSubscription(user_id=uid, plan=plan, status="active", list_price=max(1, cfg.as_int(c, "base_monthly_stars")), discount_pct=100, discount_rule="admin_grant",
                       price_stars=0, starts_at=start, expires_at=start + timedelta(days=days))
    session.add(s)
    await session.flush()
    await log_event(session, "SUB_GRANTED", admin_id, "subscription", s.id, {"user": uid, "days": days, "note": (note or "")[:120], "expires": s.expires_at.isoformat()})
    return s


async def revoke_grants(session, uid: int, admin_id: int) -> int:
    """Ends the admin-gifted periods of a user (paid periods are never touched)."""
    rows = (await session.execute(select(MkSubscription).where(MkSubscription.user_id == uid, MkSubscription.status == "active", MkSubscription.discount_rule == "admin_grant"))).scalars().all()
    for r in rows:
        r.status = "cancelled"
        await log_event(session, "SUB_GRANT_REVOKED", admin_id, "subscription", r.id, {"user": uid})
    return len(rows)


async def expire_subs(session) -> list:
    """Mark ended subscriptions as expired (logged). Returns the user ids that just lost premium."""
    now = utcnow()
    rows = (await session.execute(select(MkSubscription).where(MkSubscription.status == "active", MkSubscription.expires_at <= now))).scalars().all()
    lost = []
    for s in rows:
        s.status = "expired"
        await log_event(session, "SUB_EXPIRED", None, "subscription", s.id, {"user": s.user_id})
        if not await active_sub(session, s.user_id, now):
            lost.append(s.user_id)
    return lost


# ------------------------------------------------------------------------------------------------ products
def _clean_product(d: dict, c: dict) -> dict:
    title = " ".join(str(d.get("title", "")).split())
    desc = str(d.get("description", "")).strip()
    cat = str(d.get("category", "other")).lower()
    try:
        price = int(d.get("price_stars"))
    except (TypeError, ValueError):
        raise MarketError("invalid", "Price must be a whole number of Stars.", "দাম পূর্ণসংখ্যার Stars হতে হবে।")
    notes = str(d.get("delivery_notes", "")).strip()
    ref = str(d.get("delivery_ref", "")).strip()
    if not 3 <= len(title) <= 120:
        raise MarketError("invalid", "Title must be 3-120 characters.", "শিরোনাম ৩–১২০ অক্ষরের হতে হবে।")
    if not 10 <= len(desc) <= 2000:
        raise MarketError("invalid", "Description must be 10-2000 characters.", "বর্ণনা ১০–২০০০ অক্ষরের হতে হবে।")
    if cat not in CATEGORIES:
        raise MarketError("invalid", "Unknown category.", "অজানা ক্যাটাগরি।")
    lo, hi = cfg.as_int(c, "min_product_stars"), cfg.as_int(c, "max_product_stars")
    if not lo <= price <= hi:
        raise MarketError("invalid", f"Price must be between {lo} and {hi} Stars.", f"দাম {lo}–{hi} Stars এর মধ্যে হতে হবে।")
    if len(notes) > 2000 or len(ref) > 500:
        raise MarketError("invalid", "Delivery notes or link too long.", "ডেলিভারি নোট বা লিংক বেশি লম্বা।")
    if ref and not ref.lower().startswith(("https://", "http://")):
        raise MarketError("invalid", "The delivery reference must be a link starting with https://", "ডেলিভারি রেফারেন্স https:// দিয়ে শুরু হওয়া লিংক হতে হবে।")
    links = {}
    for key in ("product_url", "demo_url"):                       # PUBLIC links buyers can open before buying
        v = str(d.get(key, "") or "").strip()
        if v and (not v.lower().startswith("https://") or len(v) > 500 or " " in v):
            raise MarketError("invalid", "Product and demo links must start with https:// (no spaces).", "প্রোডাক্ট ও ডেমো লিংক https:// দিয়ে শুরু হতে হবে (ফাঁকা ছাড়া)।")
        links[key] = v
    return {"title": title, "description": desc, "category": cat, "price_stars": price, "delivery_notes": notes, "delivery_ref": ref, **links}


async def create_product(session, seller_id: int, data: dict) -> MkProduct:
    if not await is_premium(session, seller_id):
        raise MarketError("not_premium", "Only active Premium Sellers can list products.", "শুধু সক্রিয় প্রিমিয়াম সেলাররা পণ্য তালিকাভুক্ত করতে পারেন।")
    c = await cfg.all_values(session)
    n = await session.scalar(select(func.count(MkProduct.id)).where(MkProduct.seller_id == seller_id, MkProduct.status != "removed"))
    if n >= cfg.as_int(c, "max_products_per_seller"):
        raise MarketError("limit", "Product limit reached.", "পণ্যের সীমা শেষ।")
    p = MkProduct(seller_id=seller_id, **_clean_product(data, c))
    session.add(p)
    await session.flush()
    if "media_ids" in data:
        await apply_media(session, seller_id, p.id, data.get("media_ids"))
    await log_event(session, "PRODUCT_CREATED", seller_id, "product", p.id, {"title": p.title, "price": p.price_stars, "category": p.category})
    return p


async def update_product(session, seller_id: int, pid: str, data: dict) -> MkProduct:
    p = await session.get(MkProduct, pid)
    if not p or p.seller_id != seller_id or p.status == "removed":
        raise MarketError("not_found", "Product not found.", "পণ্য পাওয়া যায়নি।")
    if not await is_premium(session, seller_id):
        raise MarketError("not_premium", "Renew Premium Seller to edit products.", "পণ্য এডিট করতে প্রিমিয়াম সেলার রিনিউ করুন।")
    c = await cfg.all_values(session)
    merged = {k: data.get(k, getattr(p, k)) for k in ("title", "description", "category", "price_stars", "delivery_notes", "delivery_ref", "product_url", "demo_url")}
    for k, v in _clean_product(merged, c).items():
        setattr(p, k, v)
    if "media_ids" in data:
        await apply_media(session, seller_id, p.id, data.get("media_ids"))
    await log_event(session, "PRODUCT_UPDATED", seller_id, "product", p.id, {"title": p.title, "price": p.price_stars})
    return p


async def apply_media(session, seller_id: int, pid: str, ids) -> None:
    """Make the product's media exactly `ids` (max 3 images + 1 video, all uploaded by this seller). Removed ones are deleted."""
    ids = list(dict.fromkeys(str(i) for i in (ids or [])))
    rows = (await session.execute(select(MkMedia).where(MkMedia.id.in_(ids), MkMedia.seller_id == seller_id))).scalars().all() if ids else []
    rows = [r for r in rows if r.product_id in (None, pid)]
    if len(rows) != len(ids):
        raise MarketError("invalid", "A selected file is no longer available. Upload it again.", "বাছাই করা একটি ফাইল আর নেই। আবার আপলোড করুন।")
    if sum(r.kind == "image" for r in rows) > 3 or sum(r.kind == "video" for r in rows) > 1:
        raise MarketError("invalid", "At most 3 images and 1 video per product.", "প্রতি পণ্যে সর্বোচ্চ ৩টি ছবি ও ১টি ভিডিও।")
    keep = {r.id for r in rows}
    for old in (await session.execute(select(MkMedia).where(MkMedia.product_id == pid))).scalars().all():
        if old.id not in keep:
            await session.delete(old)
    for r in rows:
        r.product_id = pid
    await log_event(session, "PRODUCT_MEDIA", seller_id, "product", pid, {"images": sum(r.kind == "image" for r in rows), "videos": sum(r.kind == "video" for r in rows)})


async def media_for(session, pids) -> dict:
    out: dict = {}
    if pids:
        for m in (await session.execute(select(MkMedia).where(MkMedia.product_id.in_(list(pids))).order_by(MkMedia.kind.desc(), MkMedia.created_at))).scalars().all():
            out.setdefault(m.product_id, []).append(m)
    return out


async def purge_orphan_media(session, hours: int = 24) -> int:
    """Uploads that were never attached to a saved product."""
    cutoff = utcnow() - timedelta(hours=hours)
    rows = (await session.execute(select(MkMedia).where(MkMedia.product_id == None, MkMedia.created_at < cutoff).limit(500))).scalars().all()    # noqa: E711
    for r in rows:
        await session.delete(r)
    return len(rows)


async def set_product_status(session, seller_id: int, pid: str, status: str, admin: bool = False) -> MkProduct:
    if status not in ("active", "paused", "removed"):
        raise MarketError("invalid", "Bad status")
    p = await session.get(MkProduct, pid)
    if not p or (p.seller_id != seller_id and not admin) or p.status == "removed":
        raise MarketError("not_found", "Product not found.", "পণ্য পাওয়া যায়নি।")
    if status == "active" and not await is_premium(session, p.seller_id):
        raise MarketError("not_premium", "Renew Premium Seller to list products.", "পণ্য তালিকাভুক্ত করতে প্রিমিয়াম সেলার রিনিউ করুন।")
    old, p.status = p.status, status
    await log_event(session, "PRODUCT_STATUS", seller_id, "product", p.id, {"from": old, "to": status, "by_admin": admin})
    return p


async def visible_products(session, category: str = "", q: str = "", limit: int = 20, offset: int = 0):
    """Marketplace listing: active products whose seller currently has Premium."""
    now = utcnow()
    prem = select(MkSubscription.user_id).where(MkSubscription.status == "active", MkSubscription.expires_at > now)
    stmt = select(MkProduct).where(MkProduct.status == "active", MkProduct.seller_id.in_(prem))
    if category in CATEGORIES:
        stmt = stmt.where(MkProduct.category == category)
    if q:
        like = "%" + q.replace("%", "").replace("_", "")[:40] + "%"
        stmt = stmt.where(MkProduct.title.ilike(like))
    return (await session.execute(stmt.order_by(MkProduct.sales.desc(), MkProduct.created_at.desc()).limit(limit).offset(offset))).scalars().all()


# ------------------------------------------------------------------------------------------------ orders / escrow
async def attribution_source(session, buyer_id: int, c: dict) -> str:
    window = cfg.as_int(c, "affiliate_window_days")
    a = await session.get(MkAttribution, buyer_id)
    if not a or window <= 0 or a.ref == str(buyer_id):
        return "none"
    if utcnow() - aware(a.first_seen_at) > timedelta(days=window):
        return "none"                                           # outside the affiliate window
    return f"affiliate:{a.ref}"[:80]


async def record_attribution(session, uid: int, ref: str) -> bool:
    ref = ref[:64]
    if not ref or await session.get(MkAttribution, uid):
        return False                                             # first touch wins
    session.add(MkAttribution(user_id=uid, ref=ref))
    return True


async def _lock_order(session, order_id: str) -> MkOrder:
    o = (await session.execute(select(MkOrder).where(MkOrder.id == order_id).with_for_update())).scalar_one_or_none()
    if not o:
        raise MarketError("not_found", "Order not found.", "অর্ডার পাওয়া যায়নি।")
    return o


async def _move(session, o: MkOrder, to: str, actor: Optional[int], note: dict = None) -> None:
    if not escrow.can(o.status, to):
        raise MarketError("bad_state", f"Order is {o.status}; cannot move to {to}.", f"অর্ডারের অবস্থা {o.status}; {to}-এ যাওয়া যাবে না।")
    old, o.status = o.status, to
    await log_event(session, "ESCROW_" + to, actor, "order", o.id, {"from": old, **(note or {})})


async def create_order(session, buyer_id: int, product_id: str) -> MkOrder:
    p = await session.get(MkProduct, product_id)
    if not p or p.status != "active" or not await is_premium(session, p.seller_id):
        raise MarketError("unavailable", "This product is not available.", "এই পণ্যটি এখন পাওয়া যাচ্ছে না।")
    if p.seller_id == buyer_id:
        raise MarketError("own", "You cannot buy your own product.", "নিজের পণ্য কিনতে পারবেন না।")
    c = await cfg.all_values(session)
    src = await attribution_source(session, buyer_id, c)
    since = utcnow() - timedelta(hours=1)
    o = (await session.execute(select(MkOrder).where(MkOrder.buyer_id == buyer_id, MkOrder.product_id == p.id, MkOrder.status == "PENDING_PAYMENT",
                                                      MkOrder.created_at >= since))).scalars().first()
    if o:                                                         # re-tap: reuse, but always at the current price/source
        o.gross_stars, o.referral_source, o.title_snap = p.price_stars, src, p.title
        return o
    o = MkOrder(product_id=p.id, buyer_id=buyer_id, seller_id=p.seller_id, title_snap=p.title, gross_stars=p.price_stars, referral_source=src)
    session.add(o)
    await session.flush()
    await log_event(session, "ORDER_CREATED", buyer_id, "order", o.id, {"product": p.id, "gross": o.gross_stars, "referral_source": src})
    return o


async def check_order_payable(session, order_id: str, buyer_id: int, amount: int) -> MkOrder:
    o = await session.get(MkOrder, order_id)
    p = await session.get(MkProduct, o.product_id) if o else None
    if (not o or o.buyer_id != buyer_id or o.status != "PENDING_PAYMENT" or o.gross_stars != amount
            or not p or p.status != "active" or not await is_premium(session, o.seller_id)):
        raise MarketError("bad_payment", "This order can no longer be paid. Please open the product again.", "এই অর্ডার আর পরিশোধযোগ্য নয়। পণ্যটি আবার খুলুন।")
    return o


async def mark_paid(session, order_id: str, buyer_id: int, charge_id: str, amount: int) -> Tuple[MkOrder, bool]:
    o = await _lock_order(session, order_id)
    if o.charge_id == charge_id:
        return o, False                                           # replay of the same payment
    if o.buyer_id != buyer_id or o.gross_stars != amount:
        raise MarketError("bad_payment", "Payment does not match the order.")
    c = await cfg.all_values(session)
    aff = o.referral_source.startswith("affiliate:")
    sp = escrow.split(o.gross_stars, aff, cfg.as_int(c, "seller_pct"), cfg.as_int(c, "affiliate_pct"))
    await _move(session, o, "IN_ESCROW", buyer_id, {"charge": charge_id[:24], "gross": amount})
    o.charge_id, o.seller_stars, o.affiliate_stars, o.platform_stars = charge_id, sp["seller"], sp["affiliate"], sp["platform"]
    return o, True


async def deliver(session, order_id: str, seller_id: int, text: str, ref: str = "") -> MkOrder:
    o = await _lock_order(session, order_id)
    if o.seller_id != seller_id:
        raise MarketError("forbidden", "This is not your order.", "এটি আপনার অর্ডার নয়।")
    text, ref = (text or "").strip()[:2000], (ref or "").strip()[:500]
    if not text and not ref:
        raise MarketError("invalid", "Send the delivery (link, text or file).", "ডেলিভারি (লিংক, লেখা বা ফাইল) পাঠান।")
    if ref and not ref.startswith(("http://", "https://", "doc:", "photo:", "video:", "audio:")):
        raise MarketError("invalid", "The delivery link must start with https://", "ডেলিভারি লিংক https:// দিয়ে শুরু হতে হবে।")
    c = await cfg.all_values(session)
    await _move(session, o, "DELIVERED", seller_id)
    now = utcnow()
    o.delivery_text, o.delivery_ref, o.delivered_at = text, ref, now
    hrs = cfg.as_int(c, "auto_release_hours")
    o.release_at = now + timedelta(hours=hrs) if hrs else None
    return o


async def _release(session, o: MkOrder, actor: Optional[int], how: str, resolution: str = "") -> None:
    """DELIVERED/DISPUTED -> COMPLETED and write the commission split to the ledger (unique per order and kind)."""
    await _move(session, o, "COMPLETED", actor, {"how": how, "seller": o.seller_stars, "affiliate": o.affiliate_stars, "platform": o.platform_stars, "referral_source": o.referral_source})
    o.completed_at = utcnow()
    if resolution:
        o.resolution, o.resolved_by, o.resolved_at = resolution, actor, o.completed_at
    existing = {k for (k,) in (await session.execute(select(MkLedger.kind).where(MkLedger.order_id == o.id))).all()}
    aff_uid = int(o.referral_source.split(":", 1)[1]) if o.referral_source.startswith("affiliate:") and o.referral_source.split(":", 1)[1].isdigit() else 0
    for kind, uid, stars in (("seller", o.seller_id, o.seller_stars), ("affiliate", aff_uid, o.affiliate_stars), ("platform", 0, o.platform_stars)):
        if stars > 0 and kind not in existing:
            session.add(MkLedger(order_id=o.id, user_id=uid, kind=kind, stars=stars, note=o.referral_source if kind == "affiliate" else ""))
    p = await session.get(MkProduct, o.product_id)
    if p:
        p.sales += 1


async def confirm(session, order_id: str, buyer_id: int) -> Tuple[MkOrder, bool]:
    o = await _lock_order(session, order_id)
    if o.buyer_id != buyer_id:
        raise MarketError("forbidden", "This is not your order.", "এটি আপনার অর্ডার নয়।")
    if o.status == "COMPLETED":
        return o, False
    await _release(session, o, buyer_id, "buyer_confirmed")
    return o, True


async def auto_release_due(session) -> list:
    now = utcnow()
    ids = [i for (i,) in (await session.execute(select(MkOrder.id).where(MkOrder.status == "DELIVERED", MkOrder.release_at != None,    # noqa: E711
                                                                         MkOrder.release_at <= now).limit(200))).all()]
    done = []
    for oid in ids:
        o = await _lock_order(session, oid)
        if o.status == "DELIVERED":
            await _release(session, o, None, "auto_release")
            done.append(o)
    return done


async def raise_dispute(session, order_id: str, buyer_id: int, reason: str) -> MkOrder:
    o = await _lock_order(session, order_id)
    if o.buyer_id != buyer_id:
        raise MarketError("forbidden", "This is not your order.", "এটি আপনার অর্ডার নয়।")
    reason = " ".join((reason or "").split())
    if len(reason) < 10:
        raise MarketError("invalid", "Please describe the problem (at least 10 characters).", "সমস্যাটি লিখুন (কমপক্ষে ১০ অক্ষর)।")
    await _move(session, o, "DISPUTED", buyer_id, {"action": "RAISE_DISPUTE", "reason": reason[:200]})
    o.dispute_reason, o.dispute_by, o.release_at = reason[:500], buyer_id, None
    return o


async def resolve_release(session, order_id: str, admin_id: int) -> MkOrder:
    o = await _lock_order(session, order_id)
    if o.status == "COMPLETED" and o.resolution == "RELEASE_TO_SELLER":
        return o
    await _release(session, o, admin_id, "admin_resolution", "RELEASE_TO_SELLER")
    return o


async def begin_refund(session, order_id: str) -> MkOrder:
    o = await session.get(MkOrder, order_id)
    if not o:
        raise MarketError("not_found", "Order not found.")
    if o.status != "DISPUTED" and not (o.status == "REFUNDED"):
        raise MarketError("bad_state", f"Order is {o.status}; only disputed orders can be refunded.")
    if not o.charge_id:
        raise MarketError("no_charge", "No payment is recorded for this order.")
    return o


async def finish_refund(session, order_id: str, admin_id: Optional[int]) -> MkOrder:
    o = await _lock_order(session, order_id)
    if o.status == "REFUNDED":
        return o
    await _move(session, o, "REFUNDED", admin_id, {"gross": o.gross_stars})
    o.resolution, o.resolved_by, o.resolved_at = "REFUND_TO_BUYER", admin_id, utcnow()
    o.seller_stars = o.affiliate_stars = o.platform_stars = 0
    session.add(MkLedger(order_id=o.id, user_id=o.buyer_id, kind="refund", stars=o.gross_stars, note="refunded to buyer"))
    return o


async def cancel_stale(session, hours: int = 24) -> int:
    cutoff = utcnow() - timedelta(hours=hours)
    rows = (await session.execute(select(MkOrder.id).where(MkOrder.status == "PENDING_PAYMENT", MkOrder.created_at < cutoff).limit(500))).all()
    n = 0
    for (oid,) in rows:
        o = await _lock_order(session, oid)
        if o.status == "PENDING_PAYMENT":
            await _move(session, o, "CANCELLED", None, {"reason": "unpaid"})
            n += 1
    return n


async def seller_balance(session, uid: int) -> int:
    """Stars earned by this seller (released orders) minus payouts recorded by the admin."""
    return int(await session.scalar(select(func.coalesce(func.sum(MkLedger.stars), 0)).where(MkLedger.user_id == uid, MkLedger.kind.in_(("seller", "payout")))) or 0)


async def record_payout(session, uid: int, stars: int, admin_id: int, note: str = "") -> int:
    bal = await seller_balance(session, uid)
    if stars <= 0 or stars > bal:
        raise MarketError("invalid", f"Payout must be between 1 and the balance ({bal}).")
    session.add(MkLedger(order_id=None, user_id=uid, kind="payout", stars=-stars, note=(note or "manual payout")[:160]))
    await log_event(session, "PAYOUT_RECORDED", admin_id, "user", str(uid), {"stars": stars, "note": note[:100]})
    return bal - stars
