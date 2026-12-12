"""Read-only queries: user dashboard / history and the admin analytics + claim lists."""
from collections import defaultdict
from datetime import timedelta
from typing import Optional

from sqlalchemy import func, or_, select

from database import User
from spin import service as svc
from spin.models import SpinClaim, SpinPrize, SpinRecord, SpinWheel

STATUSES = ("pending", "approved", "delivered", "rejected", "expired")


async def user_stats(session, uid: int) -> dict:
    spins = int(await session.scalar(select(func.count(SpinRecord.id)).where(SpinRecord.user_id == uid)) or 0)
    by = {s: n for s, n in (await session.execute(select(SpinClaim.status, func.count(SpinClaim.id)).where(SpinClaim.user_id == uid).group_by(SpinClaim.status))).all()}
    spent = await session.scalar(select(func.coalesce(func.sum(SpinRecord.cost), 0)).where(SpinRecord.user_id == uid))
    return {"total_spins": spins, "rewards_won": sum(by.values()), "pending": by.get("pending", 0), "approved": by.get("approved", 0) + by.get("delivered", 0),
            "delivered": by.get("delivered", 0), "rejected": by.get("rejected", 0), "expired": by.get("expired", 0), "coins_spent": float(spent or 0)}


async def history(session, uid: int, status: str = "all", page: int = 0, size: int = 20) -> dict:
    q = select(SpinRecord, SpinClaim).outerjoin(SpinClaim, SpinClaim.id == SpinRecord.claim_id).where(SpinRecord.user_id == uid)
    if status in STATUSES:
        q = q.where(SpinClaim.status == status)
    rows = (await session.execute(q.order_by(SpinRecord.created_at.desc()).limit(size + 1).offset(page * size))).all()
    items = [{"spin_id": r.id, "at": r.created_at.isoformat(), "wheel": r.wheel_name, "prize": r.prize_name, "icon": r.prize_icon, "type": r.prize_type, "spent": float(r.cost), "free": bool(r.free_ticket),
              "delivery_mode": r.delivery_mode, "claim": ({"code": c.code, "status": c.status, "reject_reason": c.reject_reason} if c else None)} for r, c in rows[:size]]
    return {"items": items, "more": len(rows) > size}


async def analytics(session, days: int = 30) -> dict:
    days = max(1, min(int(days), 365))
    since = svc.now() - timedelta(days=days)
    recs = (await session.execute(select(SpinRecord.created_at, SpinRecord.cost, SpinRecord.prize_type, SpinRecord.prize_value, SpinRecord.user_id, SpinRecord.wheel_name, SpinRecord.prize_name, SpinRecord.delivery_mode)
                                  .where(SpinRecord.created_at >= since).limit(300000))).all()
    series, wheels, prizes = defaultdict(lambda: {"spins": 0, "spent": 0.0, "awarded": 0.0}), defaultdict(lambda: {"spins": 0, "spent": 0.0, "won": 0}), defaultdict(int)
    users = set()
    for at, cost, ptype, pval, uid, wname, pname, mode in recs:
        d = (at if at.tzinfo else at).date().isoformat()
        series[d]["spins"] += 1
        series[d]["spent"] += float(cost)
        wheels[wname]["spins"] += 1
        wheels[wname]["spent"] += float(cost)
        users.add(uid)
        if ptype != "none":
            wheels[wname]["won"] += 1
            prizes[pname] += 1
        if ptype == "coins":
            series[d]["awarded"] += float(pval)
    claims = {s: n for s, n in (await session.execute(select(SpinClaim.status, func.count(SpinClaim.id)).where(SpinClaim.created_at >= since).group_by(SpinClaim.status))).all()}
    deliv = {m: n for m, n in (await session.execute(select(SpinClaim.delivery_mode, func.count(SpinClaim.id)).where(SpinClaim.created_at >= since, SpinClaim.status == "delivered").group_by(SpinClaim.delivery_mode))).all()}
    pending_all = int(await session.scalar(select(func.count(SpinClaim.id)).where(SpinClaim.status == "pending")) or 0)
    days_list = [(since + timedelta(days=i + 1)).date().isoformat() for i in range(days)] if days <= 90 else sorted(series)
    return {"days": days, "total_spins": len(recs), "active_users": len(users), "coins_spent": round(sum(float(r[1]) for r in recs), 2),
            "coins_awarded": round(sum(float(r[3]) for r in recs if r[2] == "coins"), 2), "prizes_won": sum(1 for r in recs if r[2] != "none"),
            "claims": {s: claims.get(s, 0) for s in STATUSES}, "pending_now": pending_all, "auto_deliveries": deliv.get("auto", 0), "manual_deliveries": deliv.get("manual", 0),
            "popular_prizes": sorted(({"prize": k, "wins": v} for k, v in prizes.items()), key=lambda x: -x["wins"])[:5],
            "wheels": sorted(({"wheel": k, **v} for k, v in wheels.items()), key=lambda x: -x["spins"]),
            "series": [{"day": d, **series.get(d, {"spins": 0, "spent": 0.0, "awarded": 0.0})} for d in days_list]}


async def claims_list(session, status: str = "", q: str = "", page: int = 0, size: int = 20) -> dict:
    stmt = select(SpinClaim, User).join(User, User.id == SpinClaim.user_id)
    if status in STATUSES:
        stmt = stmt.where(SpinClaim.status == status)
    q = (q or "").strip().lstrip("#")
    if q:
        like = f"%{q[:30]}%"
        conds = [SpinClaim.code.ilike(like), SpinClaim.prize_name.ilike(like)]
        if q.isdigit():
            conds.append(SpinClaim.user_id == int(q))
        stmt = stmt.where(or_(*conds))
    rows = (await session.execute(stmt.order_by(SpinClaim.created_at.desc()).limit(size + 1).offset(page * size))).all()
    return {"items": [admin_claim(c, u) for c, u in rows[:size]], "more": len(rows) > size}


def admin_claim(c: SpinClaim, u: Optional[User]) -> dict:
    d = svc.claim_dto(c)
    d.update({"user_id": c.user_id, "username": getattr(u, "username", None) if u else None, "name": getattr(u, "first_name", None) if u else None, "admin_note": c.admin_note, "note": c.note,
              "decided_by": c.decided_by, "prize_description": c.prize_description})
    return d


async def user_history(session, uid: int) -> dict:
    prev = (await session.execute(select(SpinClaim).where(SpinClaim.user_id == uid).order_by(SpinClaim.created_at.desc()).limit(10))).scalars().all()
    st = await user_stats(session, uid)
    return {"stats": st, "claims": [svc.claim_dto(c) for c in prev]}
