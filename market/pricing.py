"""Deterministic Stars pricing for the Premium Seller plan. The backend is the only place a final price is computed:
the client only ever says which plan it wants. Rule (default "highest"): among the discounts a user is eligible for
(billing-cycle discount, new-user, renewal, promo, custom) only the HIGHEST applies, so discounts never stack by accident.
Admins can switch to "stack" (sum, capped by max_discount_pct)."""
from datetime import date, datetime, timezone
from typing import List, Optional, Tuple

from sqlalchemy import func, select

from market import cfg
from market.models import MkSubscription, MkUserDiscount

PLANS = {"monthly": (1, 30), "yearly": (12, 365)}        # months billed, days granted


def compute(base: int, plan: str, yearly_pct: int, candidates: List[Tuple[str, int]], mode: str = "highest", cap: int = 90) -> dict:
    months, days = PLANS[plan]
    list_price = base * months
    cands = [(n, p) for n, p in candidates if p > 0]
    if plan == "yearly" and yearly_pct > 0:
        cands.append(("yearly", yearly_pct))
    if not cands:
        pct, rule = 0, "none"
    elif mode == "stack":
        pct, rule = min(cap, sum(p for _, p in cands)), "stack:" + "+".join(n for n, _ in cands)
    else:
        rule, pct = max(cands, key=lambda c: c[1])        # ties: first listed wins (stable order)
    price = max(1, (list_price * (100 - pct) + 50) // 100)    # half-up whole Stars
    return {"plan": plan, "days": days, "list_price": list_price, "discount_pct": pct, "discount_rule": rule, "price": price, "candidates": cands}


def promo_active(c: dict, today: date) -> bool:
    if cfg.as_int(c, "promo_discount_pct") <= 0:
        return False
    start, end = c.get("promo_start") or "", c.get("promo_end") or ""
    if start or end:
        return (not start or today >= date.fromisoformat(start)) and (not end or today <= date.fromisoformat(end))
    m = cfg.as_int(c, "promo_month")
    return bool(m) and today.month == m                   # no window and no month = promo off (never accidentally permanent)


async def quote(session, uid: int, plan: str, now: Optional[datetime] = None) -> dict:
    if plan not in PLANS:
        raise ValueError("bad plan")
    now = now or datetime.now(timezone.utc)
    c = await cfg.all_values(session)
    paid_before = await session.scalar(select(func.count(MkSubscription.id)).where(
        MkSubscription.user_id == uid, MkSubscription.status.in_(("active", "expired")), MkSubscription.price_stars > 0))
    cands = []
    cands.append(("renewal", cfg.as_int(c, "renewal_discount_pct")) if paid_before else ("new_user", cfg.as_int(c, "new_user_discount_pct")))
    ud = await session.get(MkUserDiscount, uid)
    if ud and ud.pct > 0 and (ud.expires_at is None or (ud.expires_at if ud.expires_at.tzinfo else ud.expires_at.replace(tzinfo=timezone.utc)) > now):
        cands.append(("custom", ud.pct))
    if promo_active(c, now.date()):
        cands.append(("promo", cfg.as_int(c, "promo_discount_pct")))
    q = compute(cfg.as_int(c, "base_monthly_stars"), plan, cfg.as_int(c, "yearly_discount_pct"), cands, c.get("discount_rule", "highest"), cfg.as_int(c, "max_discount_pct"))
    q["base_monthly"] = cfg.as_int(c, "base_monthly_stars")
    q["renewal"] = bool(paid_before)
    return q
