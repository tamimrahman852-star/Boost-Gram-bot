"""Lucky Spin API (Mini App). The client only names a wheel and a request id; the winner, the price and every rule are decided here.
Admin routes check ADMIN_IDS on every call."""
from fastapi import APIRouter, Body, Depends
from sqlalchemy import func, select

from api import Ctx, auth, get_bot
from config import ADMIN_IDS, logger
from database import User, UserPass, redis_client
from spin import engine, notify, service as svc, settings as SS, stats
from spin.models import SpinClaim, SpinPrize, SpinRecord, SpinSetting, SpinUserLimit, SpinWheel, SpinAdminLog

router = APIRouter(prefix="/api/spin")


def _err(ctx: Ctx, e: "svc.SpinError"):
    return ctx.err(e.code, e.bn, e.en, e.status)


def _admin(ctx: Ctx):
    if ctx.uid not in ADMIN_IDS:
        raise ctx.err("forbidden", "অনুমতি নেই।", "Not allowed", 403)


def _prize_dto(p: SpinPrize, show_odds: bool, admin: bool = False) -> dict:
    sold_out = (p.quantity is not None and p.quantity <= 0) or (p.max_winners is not None and p.awarded >= p.max_winners)
    d = {"id": p.id, "name": p.name, "icon": p.icon, "color": p.color, "type": p.ptype, "value": float(p.value), "duration_days": p.duration_days, "description": p.description,
         "delivery_mode": p.delivery_mode, "sold_out": bool(sold_out), "limited": p.quantity is not None,
         "probability": float(p.probability) if (show_odds or admin) else None}
    if admin:
        d.update({"quantity": p.quantity, "max_winners": p.max_winners, "per_user_limit": p.per_user_limit, "awarded": p.awarded, "claim_expiry_hours": p.claim_expiry_hours, "status": p.status, "position": p.position})
    return d


async def _wheel_dto(ctx: Ctx, w: SpinWheel, st: dict, admin: bool = False) -> dict:
    prizes = await svc.active_prizes(ctx.session, w.id)
    all_prizes = (await ctx.session.execute(select(SpinPrize).where(SpinPrize.wheel_id == w.id, SpinPrize.status != "removed").order_by(SpinPrize.position, SpinPrize.created_at, SpinPrize.id))).scalars().all() if admin else prizes
    limit = await svc.daily_limit_for(ctx.session, ctx.uid, w, st)
    used = await svc.spins_today(ctx.session, ctx.uid, w.id)
    ticket = bool(w.allow_free_ticket) and bool(await ctx.session.scalar(select(func.count(UserPass.id)).where(UserPass.user_id == ctx.uid, UserPass.kind == "spin_free", UserPass.expires_at > svc.now())))
    user_level = (await ctx.session.execute(select(User.level).where(User.id == ctx.uid))).scalar() or 1
    d = {"id": w.id, "name": w.name, "description": w.description, "status": w.status, "cost": float(svc.cost_for(w, st)), "daily_limit": limit, "spins_today": used, "spins_left": max(0, limit - used),
         "free_ticket": ticket, "min_level": w.min_level, "start_at": svc.aw(w.start_at).isoformat() if w.start_at else None, "end_at": svc.aw(w.end_at).isoformat() if w.end_at else None,
         "closed_reason": svc.wheel_open(w, user_level), "show_probabilities": bool(w.show_probabilities),
         "prizes": [_prize_dto(p, bool(w.show_probabilities), admin) for p in (all_prizes if admin else prizes)]}
    if admin:
        d.update({"redistribute": w.redistribute, "allow_free_ticket": bool(w.allow_free_ticket), "spin_cost": float(w.spin_cost) if w.spin_cost is not None else None, "daily_limit_raw": w.daily_limit,
                  "prob_total": round(sum(engine.milli(p.probability) for p in all_prizes if p.status == "active") / engine.MILLI, 3)})
    return d


# ------------------------------------------------------------------------------------------------ user
@router.get("/overview")
async def overview(ctx: Ctx = Depends(auth)):
    st = await SS.load(ctx.session)
    wheels = (await ctx.session.execute(select(SpinWheel).where(SpinWheel.status == "published").order_by(SpinWheel.sort, SpinWheel.created_at))).scalars().all()
    bal = (await ctx.session.execute(select(User.balance).where(User.id == ctx.uid))).scalar()
    return {"enabled": st["enabled"] == "1", "maintenance": st["maintenance"] == "1", "maintenance_msg": st["maintenance_msg"], "balance": float(bal or 0), "admin": ctx.uid in ADMIN_IDS,
            "wheels": [await _wheel_dto(ctx, w, st) for w in wheels], "stats": await stats.user_stats(ctx.session, ctx.uid)}


@router.post("/wheels/{wid}/spin")
async def do_spin(wid: str, body: dict = Body(...), ctx: Ctx = Depends(auth)):
    n = await redis_client.incr(f"spin:rl:{ctx.uid}")                       # API rate limit: 6 requests / 10 s per user
    if n == 1:
        await redis_client.expire(f"spin:rl:{ctx.uid}", 10)
    if n > 6:
        raise ctx.err("rate_limited", "একটু ধীরে চেষ্টা করুন।", "Too many requests. Slow down.", 429)
    try:
        res = await svc.spin(ctx.session, ctx.uid, wid, str(body.get("request_id") or ""))
        await ctx.session.commit()
    except svc.SpinError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    if not res.get("replay"):
        try:
            await notify.after_spin(get_bot(), ctx.session, res)
        except Exception:
            logger.exception("spin notification failed")
    return res


@router.get("/history")
async def history(status: str = "all", page: int = 0, ctx: Ctx = Depends(auth)):
    return await stats.history(ctx.session, ctx.uid, status, max(0, min(page, 500)))


# ------------------------------------------------------------------------------------------------ admin: settings and wheels
@router.get("/admin/overview")
async def admin_overview(ctx: Ctx = Depends(auth)):
    _admin(ctx)
    st = await SS.load(ctx.session)
    wheels = (await ctx.session.execute(select(SpinWheel).where(SpinWheel.status != "archived").order_by(SpinWheel.sort, SpinWheel.created_at))).scalars().all()
    out = []
    for w in wheels:
        spins = await ctx.session.scalar(select(func.count(SpinRecord.id)).where(SpinRecord.wheel_id == w.id))
        out.append({"id": w.id, "name": w.name, "status": w.status, "cost": float(svc.cost_for(w, st)), "spins": int(spins or 0)})
    return {"settings": {k: st[k] for k in SS.EDITABLE if k in st}, "defaults": {k: SS.TEMPLATE_DEFAULTS[k][0] for k in SS.TEMPLATE_DEFAULTS}, "placeholders": sorted(SS.ALLOWED_PLACEHOLDERS), "wheels": out,
            "types": list(engine.TYPES), "pending": int(await ctx.session.scalar(select(func.count(SpinClaim.id)).where(SpinClaim.status == "pending")) or 0)}


@router.post("/admin/settings")
async def admin_setting(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    _admin(ctx)
    try:
        old, new = await svc.set_setting(ctx.session, str(body.get("key")), str(body.get("value", "")), ctx.uid)
        await ctx.session.commit()
    except svc.SpinError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    return {"old": old, "new": new}


@router.get("/admin/wheels/{wid}")
async def admin_wheel(wid: str, ctx: Ctx = Depends(auth)):
    _admin(ctx)
    w = await ctx.session.get(SpinWheel, wid)
    if not w:
        raise ctx.err("not_found", "হুইল নেই।", "Wheel not found", 404)
    return await _wheel_dto(ctx, w, await SS.load(ctx.session), admin=True)


@router.post("/admin/wheels")
async def admin_create(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    _admin(ctx)
    try:
        w = await svc.save_wheel(ctx.session, ctx.uid, None, body)
        await ctx.session.commit()
    except svc.SpinError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    return await _wheel_dto(ctx, w, await SS.load(ctx.session), admin=True)


@router.post("/admin/wheels/{wid}")
async def admin_update(wid: str, body: dict = Body(...), ctx: Ctx = Depends(auth)):
    _admin(ctx)
    try:
        w = await svc.save_wheel(ctx.session, ctx.uid, wid, body)
        await ctx.session.commit()
    except svc.SpinError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    return await _wheel_dto(ctx, w, await SS.load(ctx.session), admin=True)


@router.post("/admin/wheels/{wid}/status")
async def admin_status(wid: str, body: dict = Body(...), ctx: Ctx = Depends(auth)):
    _admin(ctx)
    try:
        w = await svc.set_wheel_status(ctx.session, ctx.uid, wid, str(body.get("status")))
        await ctx.session.commit()
    except svc.SpinError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    return {"id": w.id, "status": w.status}


@router.post("/admin/wheels/{wid}/delete")
async def admin_delete(wid: str, ctx: Ctx = Depends(auth)):
    _admin(ctx)
    try:
        r = await svc.delete_wheel(ctx.session, ctx.uid, wid)
        await ctx.session.commit()
    except svc.SpinError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    return {"result": r}


@router.post("/admin/wheels/{wid}/simulate")
async def admin_simulate(wid: str, body: dict = Body(default={}), ctx: Ctx = Depends(auth)):
    """Preview the real odds (including stock and the redistribution mode) with up to 100,000 virtual spins. Nothing is saved or charged."""
    _admin(ctx)
    w = await ctx.session.get(SpinWheel, wid)
    if not w:
        raise ctx.err("not_found", "হুইল নেই।", "Wheel not found", 404)
    n = max(100, min(int(body.get("n") or 10000), 100000))
    return engine.simulate(await svc.active_prizes(ctx.session, wid), n, w.redistribute)


@router.post("/admin/probabilities")
async def admin_odds(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    """Show or hide the winning chances on ALL wheels at once."""
    _admin(ctx)
    n = await svc.set_all_probability_visibility(ctx.session, ctx.uid, bool(body.get("show")))
    await ctx.session.commit()
    return {"changed": n, "show": bool(body.get("show"))}


@router.post("/admin/user-limit")
async def admin_user_limit(body: dict = Body(...), ctx: Ctx = Depends(auth)):
    _admin(ctx)
    try:
        uid, lim, wid = int(body.get("user_id")), int(body.get("daily_limit")), str(body.get("wheel_id") or "")
    except (TypeError, ValueError):
        raise ctx.err("invalid", "ভুল মান।", "Invalid values")
    if not 0 <= lim <= 1000 or not await ctx.session.scalar(select(func.count(User.id)).where(User.id == uid)):
        raise ctx.err("invalid", "ইউজার বা সীমা ভুল।", "Unknown user or limit (0-1000)")
    row = await ctx.session.get(SpinUserLimit, (uid, wid))
    if lim == 0 and row:
        await ctx.session.delete(row)                                              # 0 removes the override
    elif lim:
        if row:
            row.daily_limit = lim
        else:
            ctx.session.add(SpinUserLimit(user_id=uid, wheel_id=wid, daily_limit=lim, created_by=ctx.uid))
    await svc.admin_log(ctx.session, ctx.uid, "user_limit", "user", str(uid), "", f"{wid or 'all'}={lim}")
    await ctx.session.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------------------------ admin: claims, analytics, logs
@router.get("/admin/claims")
async def admin_claims(status: str = "", q: str = "", page: int = 0, ctx: Ctx = Depends(auth)):
    _admin(ctx)
    return await stats.claims_list(ctx.session, status, q, max(0, min(page, 500)))


@router.get("/admin/claims/{cid}")
async def admin_claim(cid: str, ctx: Ctx = Depends(auth)):
    _admin(ctx)
    c = await ctx.session.get(SpinClaim, cid)
    if not c:
        raise ctx.err("not_found", "ক্লেইম নেই।", "Claim not found", 404)
    u = await ctx.session.get(User, c.user_id)
    return {"claim": stats.admin_claim(c, u), "user": await stats.user_history(ctx.session, c.user_id)}


async def _decide(ctx: Ctx, cid: str, action: str, body: dict):
    _admin(ctx)
    try:
        if action == "approve":
            c, changed = await svc.approve(ctx.session, cid, ctx.uid)
        elif action == "reject":
            c, changed = await svc.reject(ctx.session, cid, ctx.uid, str(body.get("reason") or ""))
        elif action == "deliver":
            c, changed = await svc.mark_delivered(ctx.session, cid, ctx.uid)
        else:
            c, changed = await svc.add_note(ctx.session, cid, ctx.uid, str(body.get("note") or "")), False
        await ctx.session.commit()
    except svc.SpinError as e:
        await ctx.session.rollback()
        raise _err(ctx, e)
    if changed and action in ("approve", "reject"):
        try:
            await notify.after_decision(get_bot(), ctx.session, c, "approved" if action == "approve" else "rejected")
        except Exception:
            logger.exception("decision notification failed")
    return {"claim": svc.claim_dto(c), "changed": changed, "admin_note": c.admin_note}


@router.post("/admin/claims/{cid}/approve")
async def claim_approve(cid: str, ctx: Ctx = Depends(auth)):
    return await _decide(ctx, cid, "approve", {})


@router.post("/admin/claims/{cid}/reject")
async def claim_reject(cid: str, body: dict = Body(...), ctx: Ctx = Depends(auth)):
    return await _decide(ctx, cid, "reject", body)


@router.post("/admin/claims/{cid}/deliver")
async def claim_deliver(cid: str, ctx: Ctx = Depends(auth)):
    return await _decide(ctx, cid, "deliver", {})


@router.post("/admin/claims/{cid}/note")
async def claim_note(cid: str, body: dict = Body(...), ctx: Ctx = Depends(auth)):
    return await _decide(ctx, cid, "note", body)


@router.get("/admin/analytics")
async def admin_analytics(days: int = 30, ctx: Ctx = Depends(auth)):
    _admin(ctx)
    return await stats.analytics(ctx.session, days)


@router.get("/admin/logs")
async def admin_logs(ctx: Ctx = Depends(auth)):
    _admin(ctx)
    rows = (await ctx.session.execute(select(SpinAdminLog).order_by(SpinAdminLog.created_at.desc()).limit(60))).scalars().all()
    return {"items": [{"at": r.created_at.isoformat(), "admin": r.admin_id, "action": r.action, "entity": f"{r.entity}:{r.entity_id[:8]}", "old": r.old_value[:120], "new": r.new_value[:120]} for r in rows]}
