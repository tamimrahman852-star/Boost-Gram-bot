"""Lucky Spin business logic. Every money/prize step runs in ONE database transaction with row locks:
user row (coins), prize rows (stock), claim row (approval). Replaying a request can never charge or reward twice."""
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select, update

from config import GrowthRules as G
from database import Transaction, TransactionType, User, UserPass
from spin import engine, settings as SS
from spin.models import SpinAdminLog, SpinClaim, SpinDeliveryLog, SpinPrize, SpinRecord, SpinSetting, SpinUserLimit, SpinWheel

_CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_REQ = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class SpinError(Exception):
    def __init__(self, code: str, en: str, bn: str = "", status: int = 400):
        super().__init__(en)
        self.code, self.en, self.bn, self.status = code, en, bn or en, status


def now() -> datetime:
    return datetime.now(timezone.utc)


def aw(d: Optional[datetime]) -> Optional[datetime]:
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def _tx(user: User, amount: Decimal, desc: str) -> Transaction:
    # same pattern as the legacy spin: ADMIN_ADJUSTMENT + reference "spin"; the prize is in-app credit (not counted as earned, never withdrawable)
    return Transaction(user_id=user.id, amount=amount, type=TransactionType.ADMIN_ADJUSTMENT, description=desc[:255], reference_type="spin", balance_after=user.balance)


def label(name: str, ptype: str, days: int) -> str:
    return f"{name} ({days} Days)" if ptype in ("premium", "seller", "promotion") and days and str(days) not in name else name


async def admin_log(session, admin_id: int, action: str, entity: str, entity_id: str, old="", new="") -> None:
    session.add(SpinAdminLog(admin_id=admin_id, action=action, entity=entity, entity_id=str(entity_id)[:64], old_value=str(old)[:3000], new_value=str(new)[:3000]))


async def delivery_log(session, claim_id: str, action: str, detail: str = "", actor: Optional[int] = None) -> None:
    session.add(SpinDeliveryLog(claim_id=claim_id, action=action[:40], detail=detail[:2000], actor_id=actor))


# ----------------------------------------------------------------------------------------------------- settings / seed
async def set_setting(session, key: str, value: str, admin_id: int) -> tuple:
    try:
        new = SS.validate(key, value)
    except SS.SettingError as e:
        raise SpinError("invalid", str(e))
    row = await session.get(SpinSetting, key)
    old = row.value if row else SS.defaults().get(key, "")
    if row:
        row.value, row.updated_by, row.updated_at = new, admin_id, now()
    else:
        session.add(SpinSetting(key=key, value=new, updated_by=admin_id))
    await admin_log(session, admin_id, "setting", "setting", key, old, new)
    return old, new


async def seed_default_wheel(session) -> bool:
    """First start only: turn the old hard-coded SPIN_PRIZES into a real wheel so the Lucky Spin keeps working and can now be edited."""
    st = await SS.load(session)
    if st["seeded"] == "1":
        return False
    flag = await session.get(SpinSetting, "seeded")
    if flag:
        flag.value = "1"
    else:
        session.add(SpinSetting(key="seeded", value="1"))
    if await session.scalar(select(func.count(SpinWheel.id))):          # someone already created wheels: never add ours on top
        return False
    w = SpinWheel(name="Lucky Spin", description="Spin & Get Amazing Rewards!", status="published", sort=0)
    session.add(w)
    await session.flush()
    total = sum(x for _, x in G.SPIN_PRIZES)
    palette = ["#475569", "#7c3aed", "#2563eb", "#059669", "#d97706", "#dc2626"]
    icons = {0: "😅", 10000: "🪙", 20000: "💰", 40000: "💎", 100000: "👑", 500000: "🏆"}
    for i, (prize, weight) in enumerate(G.SPIN_PRIZES):
        session.add(SpinPrize(wheel_id=w.id, position=i, name=("No Reward" if prize == 0 else f"{prize:,} GRAM"), icon=icons.get(prize, "🎁"), color=palette[i % len(palette)],
                              ptype="none" if prize == 0 else "coins", value=Decimal(prize), probability=(Decimal(weight) * 100 / Decimal(total)).quantize(Decimal("0.001")),
                              delivery_mode="auto", description="" if prize else "Better luck next time"))
    w.show_probabilities = 0                                            # the seeded wheel does not reveal its chances either
    return True


# ----------------------------------------------------------------------------------------------------- wheel builder
def _clean_wheel(d: dict) -> dict:
    name = " ".join(str(d.get("name", "")).split())
    if not 1 <= len(name) <= 80:
        raise SpinError("invalid", "Wheel name must be 1-80 characters.")
    out = {"name": name, "description": str(d.get("description", ""))[:300]}
    for k in ("spin_cost",):
        v = d.get(k)
        if v in (None, ""):
            out[k] = None
        else:
            try:
                out[k] = Decimal(str(v))
            except Exception:
                raise SpinError("invalid", "Spin cost must be a number.")
            if out[k] < 0 or out[k] > Decimal("1e12"):
                raise SpinError("invalid", "Spin cost must be 0 or more.")
    v = d.get("daily_limit")
    out["daily_limit"] = None if v in (None, "") else int(v)
    if out["daily_limit"] is not None and not 1 <= out["daily_limit"] <= 1000:
        raise SpinError("invalid", "Daily limit must be 1-1000 (or empty for the global default).")
    out["min_level"] = max(1, int(d.get("min_level") or 1))
    out["redistribute"] = d.get("redistribute", "proportional")
    if out["redistribute"] not in engine.REDISTRIBUTE:
        raise SpinError("invalid", "Unknown redistribution mode.")
    out["allow_free_ticket"] = 1 if d.get("allow_free_ticket", 1) in (1, True, "1", "true") else 0
    out["show_probabilities"] = 1 if d.get("show_probabilities", 0) in (1, True, "1", "true") else 0     # default: hidden
    for k in ("start_at", "end_at"):
        v = d.get(k)
        out[k] = None if not v else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if out[k] and not out[k].tzinfo:
            out[k] = out[k].replace(tzinfo=timezone.utc)
    if out["start_at"] and out["end_at"] and out["end_at"] <= out["start_at"]:
        raise SpinError("invalid", "End must be after start.")
    return out


class _Draft:                                   # a prize as submitted, validated before touching the database
    def __init__(self, d: dict, pos: int):
        def opt(k):
            v = d.get(k)
            return None if v in (None, "") else int(v)
        self.id = d.get("id") or None
        self.position = pos
        self.name = " ".join(str(d.get("name", "")).split())
        self.icon = (str(d.get("icon") or "🎁")).strip()[:16] or "🎁"
        self.color = str(d.get("color") or "#7c3aed").strip()
        self.ptype = d.get("ptype", "coins")
        self.value = Decimal(str(d.get("value") or 0))
        self.duration_days = int(d.get("duration_days") or 0)
        self.description = str(d.get("description", ""))[:300]
        self.probability = Decimal(str(d.get("probability") or 0))
        self.quantity, self.max_winners, self.per_user_limit, self.claim_expiry_hours = opt("quantity"), opt("max_winners"), opt("per_user_limit"), opt("claim_expiry_hours")
        self.delivery_mode = d.get("delivery_mode", "auto")
        self.status = d.get("status", "active") if d.get("status", "active") in ("active", "disabled") else "active"
        self.awarded = 0
        if self.ptype == "none":
            self.value, self.duration_days = Decimal(0), 0
        if self.ptype in ("gift", "custom") and "delivery_mode" not in d:
            self.delivery_mode = "manual"


async def save_wheel(session, admin_id: int, wheel_id: Optional[str], data: dict) -> SpinWheel:
    """Create or update a wheel AND its prizes in one atomic step. If the wheel is (or becomes) published, the probabilities must total 100%."""
    fields = _clean_wheel(data)
    try:
        drafts = [_Draft(p, i) for i, p in enumerate(data.get("prizes") or [])]
    except (ValueError, ArithmeticError) as e:
        raise SpinError("invalid", f"A prize has an invalid number: {e}")
    errs = []
    for i, d in enumerate(drafts):
        errs += [f"Prize {i + 1}: {m}" for m in engine.validate_prize(d)]
    if len(drafts) > 40:
        errs.append("A wheel can have at most 40 segments.")
    wheel = await session.get(SpinWheel, wheel_id) if wheel_id else None
    if wheel_id and not wheel:
        raise SpinError("not_found", "Wheel not found.", status=404)
    target = data.get("status") or (wheel.status if wheel else "draft")
    if target not in ("draft", "published", "disabled"):
        raise SpinError("invalid", "Unknown status.")
    errs += engine.validate_wheel(drafts, publish=(target == "published"))
    if errs:
        raise SpinError("invalid", " ".join(errs[:6]))
    old = ""
    if wheel:
        old = json.dumps({"name": wheel.name, "status": wheel.status, "cost": str(wheel.spin_cost), "limit": wheel.daily_limit}, default=str)
        for k, v in fields.items():
            setattr(wheel, k, v)
    else:
        wheel = SpinWheel(created_by=admin_id, **fields)
        session.add(wheel)
        await session.flush()
    wheel.status = target
    existing = {p.id: p for p in (await session.execute(select(SpinPrize).where(SpinPrize.wheel_id == wheel.id))).scalars().all()}
    seen = set()
    for d in drafts:
        row = existing.get(d.id) if d.id else None
        if row is None:
            row = SpinPrize(wheel_id=wheel.id)
            session.add(row)
        else:
            d.awarded = row.awarded
        for k in ("position", "name", "icon", "color", "ptype", "value", "duration_days", "description", "probability", "max_winners", "per_user_limit", "delivery_mode", "claim_expiry_hours", "status"):
            setattr(row, k, getattr(d, k))
        row.quantity = d.quantity
        await session.flush()
        seen.add(row.id)
    for pid, row in existing.items():
        if pid not in seen:
            has = await session.scalar(select(func.count(SpinRecord.id)).where(SpinRecord.prize_id == pid))
            if has:
                row.status = "removed"                      # history keeps pointing at it
            else:
                await session.delete(row)
    await admin_log(session, admin_id, "wheel_save", "wheel", wheel.id, old, json.dumps({"name": wheel.name, "status": wheel.status, "prizes": len(drafts)}))
    return wheel


async def set_wheel_status(session, admin_id: int, wheel_id: str, status: str) -> SpinWheel:
    w = await session.get(SpinWheel, wheel_id)
    if not w:
        raise SpinError("not_found", "Wheel not found.", status=404)
    if status not in ("published", "disabled", "draft", "archived"):
        raise SpinError("invalid", "Unknown status.")
    if status == "published":
        errs = engine.validate_wheel((await session.execute(select(SpinPrize).where(SpinPrize.wheel_id == w.id, SpinPrize.status != "removed"))).scalars().all(), True)
        if errs:
            raise SpinError("invalid", "Cannot publish: " + " ".join(errs))
    old, w.status = w.status, status
    await admin_log(session, admin_id, "wheel_status", "wheel", w.id, old, status)
    return w


async def set_all_probability_visibility(session, admin_id: int, show: bool) -> int:
    """One switch for every wheel (used by the 'hide chances everywhere' button)."""
    n = 0
    for w in (await session.execute(select(SpinWheel).where(SpinWheel.status != "archived"))).scalars().all():
        if bool(w.show_probabilities) != show:
            w.show_probabilities = 1 if show else 0
            n += 1
    await admin_log(session, admin_id, "odds_visibility", "wheel", "all", "", "shown" if show else "hidden")
    return n


async def delete_wheel(session, admin_id: int, wheel_id: str) -> str:
    """Wheels with history are archived (the history must stay readable); empty ones are really deleted."""
    w = await session.get(SpinWheel, wheel_id)
    if not w:
        raise SpinError("not_found", "Wheel not found.", status=404)
    if await session.scalar(select(func.count(SpinRecord.id)).where(SpinRecord.wheel_id == wheel_id)):
        w.status = "archived"
        await admin_log(session, admin_id, "wheel_archive", "wheel", wheel_id)
        return "archived"
    for p in (await session.execute(select(SpinPrize).where(SpinPrize.wheel_id == wheel_id))).scalars().all():
        await session.delete(p)
    await session.delete(w)
    await admin_log(session, admin_id, "wheel_delete", "wheel", wheel_id, w.name)
    return "deleted"


# ----------------------------------------------------------------------------------------------------- user side
async def active_prizes(session, wheel_id: str, lock: bool = False) -> list:
    q = select(SpinPrize).where(SpinPrize.wheel_id == wheel_id, SpinPrize.status == "active").order_by(SpinPrize.position, SpinPrize.created_at, SpinPrize.id)
    return (await session.execute(q.with_for_update() if lock else q)).scalars().all()


def _day_start() -> datetime:
    n = now()
    return n.replace(hour=0, minute=0, second=0, microsecond=0)


async def spins_today(session, uid: int, wheel_id: str) -> int:
    return int(await session.scalar(select(func.count(SpinRecord.id)).where(SpinRecord.user_id == uid, SpinRecord.wheel_id == wheel_id, SpinRecord.created_at >= _day_start())) or 0)


async def daily_limit_for(session, uid: int, wheel: SpinWheel, st: dict) -> int:
    ul = await session.get(SpinUserLimit, (uid, wheel.id)) or await session.get(SpinUserLimit, (uid, ""))
    if ul:
        return ul.daily_limit
    return wheel.daily_limit if wheel.daily_limit is not None else int(st["global_daily_limit"])


def cost_for(wheel: SpinWheel, st: dict) -> Decimal:
    return wheel.spin_cost if wheel.spin_cost is not None else Decimal(st["global_spin_cost"])


def wheel_open(wheel: SpinWheel, user_level: int, t: Optional[datetime] = None) -> Optional[str]:
    """None when the wheel can be spun now, otherwise the reason."""
    t = t or now()
    if wheel.status != "published":
        return "not_published"
    if wheel.start_at and aw(wheel.start_at) > t:
        return "not_started"
    if wheel.end_at and aw(wheel.end_at) <= t:
        return "ended"
    if user_level < wheel.min_level:
        return "level"
    return None


REASONS = {"not_published": ("এই হুইল এখন বন্ধ।", "This wheel is not available."), "not_started": ("এই হুইল এখনো শুরু হয়নি।", "This wheel has not started yet."),
           "ended": ("এই হুইলের সময় শেষ।", "This wheel has ended."), "level": ("এই হুইলের জন্য আরও লেভেল লাগবে।", "Your level is too low for this wheel.")}


async def _free_ticket(session, uid: int):
    return (await session.execute(select(UserPass).where(UserPass.user_id == uid, UserPass.kind == "spin_free", UserPass.expires_at > now())
                                  .order_by(UserPass.expires_at).limit(1).with_for_update())).scalar_one_or_none()


def _new_code() -> str:
    return "BG" + "".join(secrets.choice(_CODE_CHARS) for _ in range(6))


async def spin(session, uid: int, wheel_id: str, request_id: str) -> dict:
    """The whole spin in one transaction. The caller commits (and sends notifications afterwards)."""
    if not _REQ.match(request_id or ""):
        raise SpinError("invalid", "Invalid request id.", "অবৈধ অনুরোধ।")
    dup = (await session.execute(select(SpinRecord).where(SpinRecord.user_id == uid, SpinRecord.request_id == request_id))).scalar_one_or_none()
    if dup:
        return await result_of(session, dup, replay=True)                      # same request again: same answer, no new charge
    st = await SS.load(session)
    if st["enabled"] != "1":
        raise SpinError("disabled", "The Lucky Spin is turned off right now.", "লাকি স্পিন এখন বন্ধ।", 403)
    if st["maintenance"] == "1":
        raise SpinError("maintenance", st["maintenance_msg"], st["maintenance_msg"], 503)
    user = (await session.execute(select(User).where(User.id == uid).with_for_update())).scalar_one()     # serialises this user's spins
    dup = (await session.execute(select(SpinRecord).where(SpinRecord.user_id == uid, SpinRecord.request_id == request_id))).scalar_one_or_none()
    if dup:                                                                     # a parallel copy of the same request finished while we waited for the lock
        return await result_of(session, dup, replay=True)
    if user.is_blocked:
        raise SpinError("blocked", "Account blocked.", "অ্যাকাউন্ট ব্লক।", 403)
    wheel = await session.get(SpinWheel, wheel_id)
    if not wheel:
        raise SpinError("not_found", "Wheel not found.", "হুইল পাওয়া যায়নি।", 404)
    why = wheel_open(wheel, user.level or 1)
    if why:
        raise SpinError(why, REASONS[why][1], REASONS[why][0], 403)
    prizes = await active_prizes(session, wheel.id, lock=True)                   # stock rows locked: two users cannot take the last unit
    limit = await daily_limit_for(session, uid, wheel, st)
    if await spins_today(session, uid, wheel.id) >= limit:
        raise SpinError("limit", "No spins left today.", "আজকের স্পিন শেষ।", 429)
    wins = {pid: n for pid, n in (await session.execute(select(SpinRecord.prize_id, func.count(SpinRecord.id)).where(SpinRecord.user_id == uid, SpinRecord.wheel_id == wheel.id)
                                                         .group_by(SpinRecord.prize_id))).all()}
    w = engine.weights(prizes, wins, wheel.redistribute)
    if not w:
        raise SpinError("exhausted", "All prizes are taken right now. Please try later.", "সব পুরস্কার এখন শেষ। পরে চেষ্টা করুন।", 409)
    ticket = await _free_ticket(session, uid) if wheel.allow_free_ticket else None
    cost = Decimal(0) if ticket else cost_for(wheel, st)
    if user.balance < cost:
        raise SpinError("insufficient_balance", "Insufficient balance.", "ব্যালেন্স কম।")
    pick = engine.select(w)                                                     # server-side, secrets.randbelow
    if ticket:
        ticket.expires_at = now() - timedelta(seconds=1)
    if cost:
        # atomic guard on top of the row lock: the balance can never go below zero, whatever happens concurrently
        res = await session.execute(update(User).where(User.id == uid, User.balance >= cost).values(balance=User.balance - cost).execution_options(synchronize_session=False))
        if res.rowcount != 1:
            raise SpinError("insufficient_balance", "Insufficient balance.", "ব্যালেন্স কম।")
        await session.refresh(user)
        session.add(_tx(user, -cost, f"Lucky Spin · {wheel.name}"))
    pick.awarded += 1
    if pick.quantity is not None:
        pick.quantity -= 1
    rec = SpinRecord(request_id=request_id, user_id=uid, wheel_id=wheel.id, prize_id=pick.id, wheel_name=wheel.name, prize_name=pick.name, prize_icon=pick.icon, prize_type=pick.ptype,
                     prize_value=pick.value, cost=cost, free_ticket=1 if ticket else 0, delivery_mode=pick.delivery_mode, segment_index=prizes.index(pick),
                     probability_snapshot=json.dumps(engine.snapshot(w)))
    session.add(rec)
    await session.flush()
    claim = None
    if pick.ptype != "none":
        claim = SpinClaim(code=_new_code(), spin_id=rec.id, user_id=uid, wheel_id=wheel.id, prize_id=pick.id, wheel_name=wheel.name, prize_name=pick.name, prize_type=pick.ptype, prize_value=pick.value,
                          duration_days=pick.duration_days, prize_description=pick.description, delivery_mode=pick.delivery_mode, status="pending",
                          expires_at=now() + timedelta(hours=pick.claim_expiry_hours) if pick.claim_expiry_hours else None)
        session.add(claim)
        await session.flush()
        rec.claim_id = claim.id
        if pick.delivery_mode == "auto":
            await try_auto_deliver(session, user, claim)
    return await result_of(session, rec, claim=claim, balance=user.balance, replay=False)


async def result_of(session, rec: SpinRecord, claim: Optional[SpinClaim] = None, balance=None, replay: bool = False) -> dict:
    if claim is None and rec.claim_id:
        claim = await session.get(SpinClaim, rec.claim_id)
    if balance is None:
        balance = (await session.execute(select(User.balance).where(User.id == rec.user_id))).scalar()
    return {"spin_id": rec.id, "segment_index": rec.segment_index, "replay": replay, "cost": float(rec.cost), "free": bool(rec.free_ticket), "balance": float(balance or 0),
            "prize": {"id": rec.prize_id, "name": rec.prize_name, "icon": rec.prize_icon, "type": rec.prize_type, "value": float(rec.prize_value)},
            "claim": claim_dto(claim) if claim else None, "delivery_mode": rec.delivery_mode}


def claim_dto(c: SpinClaim) -> dict:
    return {"id": c.id, "code": c.code, "status": c.status, "prize": c.prize_name, "type": c.prize_type, "value": float(c.prize_value), "duration_days": c.duration_days, "wheel": c.wheel_name,
            "delivery_mode": c.delivery_mode, "reject_reason": c.reject_reason, "created_at": c.created_at.isoformat() if c.created_at else None,
            "expires_at": aw(c.expires_at).isoformat() if c.expires_at else None, "delivered_at": aw(c.delivered_at).isoformat() if c.delivered_at else None}


# ----------------------------------------------------------------------------------------------------- delivery
async def grant(session, user: User, claim: SpinClaim, actor: Optional[int]) -> str:
    """Give the prize. Raises on failure (callers isolate it in a savepoint)."""
    t = claim.prize_type
    if t == "coins":
        user.balance += claim.prize_value                       # in-app credit: NOT counted as earned, so never withdrawable (same as the legacy spin)
        session.add(_tx(user, claim.prize_value, f"Lucky Spin prize · {claim.code}"))
        return f"{claim.prize_value:,.0f} coins credited"
    if t in ("premium", "promotion"):
        kind = "vip" if t == "premium" else "boost"
        cur = (await session.execute(select(func.max(UserPass.expires_at)).where(UserPass.user_id == user.id, UserPass.kind == kind))).scalar()
        cur = aw(cur)
        start = max(now(), cur) if cur and cur > now() else now()
        session.add(UserPass(user_id=user.id, kind=kind, price=Decimal(0), expires_at=start + timedelta(days=claim.duration_days)))
        return f"{kind} pass +{claim.duration_days}d"
    if t == "seller":
        from market import service as mk                                   # Premium Seller (marketplace); extends an existing period
        sub = await mk.grant_sub(session, user.id, str(claim.duration_days), 0, f"Lucky Spin {claim.code}")
        return f"seller membership until {aw(sub.expires_at):%Y-%m-%d}"
    return "recorded"                                                    # gift / custom: a person hands it over


async def try_auto_deliver(session, user: User, claim: SpinClaim) -> bool:
    """Automatic mode. If the grant fails the claim simply stays pending for an admin (the user never loses the prize)."""
    try:
        async with session.begin_nested():
            note = await grant(session, user, claim, None)
            await delivery_log(session, claim.id, "auto_delivered", note)
    except Exception as e:
        claim.note = f"auto delivery needs attention: {type(e).__name__}"[:200]
        await delivery_log(session, claim.id, "failed:" + now().isoformat(timespec="seconds"), f"{type(e).__name__}: {e}")
        return False
    claim.status, claim.delivered_at = "delivered", now()
    return True


# ----------------------------------------------------------------------------------------------------- claim management
async def _lock_claim(session, claim_id: str) -> SpinClaim:
    c = (await session.execute(select(SpinClaim).where(SpinClaim.id == claim_id).with_for_update())).scalar_one_or_none()
    if not c:
        raise SpinError("not_found", "Claim not found.", status=404)
    return c


async def _restore_stock(session, claim: SpinClaim) -> None:
    p = (await session.execute(select(SpinPrize).where(SpinPrize.id == claim.prize_id).with_for_update())).scalar_one_or_none()
    if p:
        p.awarded = max(0, p.awarded - 1)
        if p.quantity is not None:
            p.quantity += 1


async def approve(session, claim_id: str, admin_id: int) -> tuple:
    """Returns (claim, changed). Approving twice does nothing the second time."""
    c = await _lock_claim(session, claim_id)
    if c.status != "pending":
        return c, False
    user = (await session.execute(select(User).where(User.id == c.user_id).with_for_update())).scalar_one()
    c.decided_by, c.decided_at = admin_id, now()
    if c.prize_type in engine.GRANT_TYPES:
        try:
            async with session.begin_nested():
                note = await grant(session, user, c, admin_id)
                await delivery_log(session, c.id, "approved_delivered", note, admin_id)
        except Exception as e:
            raise SpinError("delivery_failed", f"Could not deliver: {type(e).__name__}. The claim stays pending.")
        c.status, c.delivered_at = "delivered", now()
    else:
        c.status = "approved"                                          # gift / custom: delivered later with "mark as delivered"
        await delivery_log(session, c.id, "approved", "", admin_id)
    await admin_log(session, admin_id, "claim_approve", "claim", c.id, "pending", c.status)
    return c, True


async def reject(session, claim_id: str, admin_id: int, reason: str) -> tuple:
    reason = " ".join((reason or "").split())
    if not 3 <= len(reason) <= 300:
        raise SpinError("invalid", "Give a rejection reason (3-300 characters).")
    c = await _lock_claim(session, claim_id)
    if c.status != "pending":
        return c, False
    c.status, c.reject_reason, c.decided_by, c.decided_at = "rejected", reason, admin_id, now()
    await _restore_stock(session, c)
    await delivery_log(session, c.id, "rejected", reason, admin_id)
    await admin_log(session, admin_id, "claim_reject", "claim", c.id, "pending", reason)
    return c, True


async def mark_delivered(session, claim_id: str, admin_id: int) -> tuple:
    c = await _lock_claim(session, claim_id)
    if c.status == "delivered":
        return c, False
    if c.prize_type not in engine.MANUAL_TYPES:
        raise SpinError("invalid", "Only gifts and custom rewards are marked as delivered by hand; other prizes are granted by Approve.")
    if c.status not in ("pending", "approved"):
        raise SpinError("bad_state", f"Claim is {c.status}.")
    c.status, c.delivered_at = "delivered", now()
    c.decided_by, c.decided_at = c.decided_by or admin_id, c.decided_at or now()
    await delivery_log(session, c.id, "delivered", "", admin_id)
    await admin_log(session, admin_id, "claim_deliver", "claim", c.id, "", "delivered")
    return c, True


async def add_note(session, claim_id: str, admin_id: int, text: str) -> SpinClaim:
    c = await _lock_claim(session, claim_id)
    text = " ".join((text or "").split())[:500]
    c.admin_note = (c.admin_note + "\n" if c.admin_note else "") + f"[{now():%Y-%m-%d %H:%M}] {admin_id}: {text}"
    await admin_log(session, admin_id, "claim_note", "claim", c.id, "", text)
    return c


async def expire_claims(session) -> list:
    rows = (await session.execute(select(SpinClaim.id).where(SpinClaim.status == "pending", SpinClaim.expires_at != None, SpinClaim.expires_at <= now()).limit(200))).all()   # noqa: E711
    out = []
    for (cid,) in rows:
        c = await _lock_claim(session, cid)
        if c.status == "pending":
            c.status = "expired"
            await _restore_stock(session, c)
            await delivery_log(session, c.id, "expired", "")
            out.append(c)
    return out
