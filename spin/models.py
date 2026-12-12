import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, engine


def _now():
    return datetime.now(timezone.utc)


def _id():
    return str(uuid.uuid4())


class SpinSetting(Base):
    """Global switches, default cost/limit and the editable notification templates."""
    __tablename__ = "spin_settings"
    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[Optional[int]] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SpinWheel(Base):
    __tablename__ = "spin_wheels"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)     # draft | published | disabled | archived
    spin_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4))             # NULL = global default cost
    daily_limit: Mapped[Optional[int]] = mapped_column(Integer)                      # NULL = global default
    min_level: Mapped[int] = mapped_column(Integer, default=1)
    start_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    redistribute: Mapped[str] = mapped_column(String(12), default="proportional")    # proportional | no_reward  (what happens to an unavailable prize's chance)
    allow_free_ticket: Mapped[int] = mapped_column(Integer, default=1)               # streak "free spin" tickets work here
    show_probabilities: Mapped[int] = mapped_column(Integer, default=0)              # winning chances are hidden from users unless the admin turns this on
    sort: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[Optional[int]] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class SpinPrize(Base):
    """One segment of a wheel. Probability is a percentage with 3 decimals; all active prizes of a published wheel must add up to 100."""
    __tablename__ = "spin_prizes"
    __table_args__ = (Index("ix_spin_prize_wheel_pos", "wheel_id", "position"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    wheel_id: Mapped[str] = mapped_column(String(36), ForeignKey("spin_wheels.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(String(60))
    icon: Mapped[str] = mapped_column(String(16), default="🎁")
    color: Mapped[str] = mapped_column(String(9), default="#7c3aed")
    ptype: Mapped[str] = mapped_column(String(10), default="coins")                  # coins | premium | seller | promotion | gift | custom | none
    value: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)                # coins amount (for coins)
    duration_days: Mapped[int] = mapped_column(Integer, default=0)                   # membership / promotion length
    description: Mapped[str] = mapped_column(String(300), default="")
    probability: Mapped[Decimal] = mapped_column(Numeric(7, 3), default=0)
    quantity: Mapped[Optional[int]] = mapped_column(Integer)                         # remaining stock, NULL = unlimited
    max_winners: Mapped[Optional[int]] = mapped_column(Integer)                      # total times this prize may ever be won, NULL = unlimited
    per_user_limit: Mapped[Optional[int]] = mapped_column(Integer)                   # times one user may win it, NULL = unlimited
    awarded: Mapped[int] = mapped_column(Integer, default=0)
    delivery_mode: Mapped[str] = mapped_column(String(8), default="auto")            # auto | manual
    claim_expiry_hours: Mapped[Optional[int]] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="active")                # active | disabled | removed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SpinRecord(Base):
    """One spin. request_id is unique per user, so repeating a request can never charge or reward twice."""
    __tablename__ = "spin_records"
    __table_args__ = (UniqueConstraint("user_id", "request_id", name="uq_spin_user_request"), Index("ix_spin_user_wheel_day", "user_id", "wheel_id", "created_at"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    request_id: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    wheel_id: Mapped[str] = mapped_column(String(36), index=True)
    prize_id: Mapped[str] = mapped_column(String(36), index=True)
    wheel_name: Mapped[str] = mapped_column(String(80))
    prize_name: Mapped[str] = mapped_column(String(60))
    prize_icon: Mapped[str] = mapped_column(String(16), default="")
    prize_type: Mapped[str] = mapped_column(String(10))
    prize_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    free_ticket: Mapped[int] = mapped_column(Integer, default=0)
    delivery_mode: Mapped[str] = mapped_column(String(8))                            # snapshot at spin time
    segment_index: Mapped[int] = mapped_column(Integer, default=0)
    probability_snapshot: Mapped[str] = mapped_column(Text, default="{}")            # the exact odds used for this draw
    claim_id: Mapped[Optional[str]] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class SpinClaim(Base):
    __tablename__ = "spin_claims"
    __table_args__ = (Index("ix_spin_claim_status_created", "status", "created_at"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    code: Mapped[str] = mapped_column(String(12), unique=True)                       # human claim id, e.g. BG7K2M9Q
    spin_id: Mapped[str] = mapped_column(String(36), unique=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    wheel_id: Mapped[str] = mapped_column(String(36))
    prize_id: Mapped[str] = mapped_column(String(36))
    wheel_name: Mapped[str] = mapped_column(String(80))
    prize_name: Mapped[str] = mapped_column(String(60))
    prize_type: Mapped[str] = mapped_column(String(10))                              # snapshots: later edits never change an existing claim
    prize_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    duration_days: Mapped[int] = mapped_column(Integer, default=0)
    prize_description: Mapped[str] = mapped_column(String(300), default="")
    delivery_mode: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(10), default="pending")               # pending | approved | rejected | delivered | expired
    admin_note: Mapped[str] = mapped_column(Text, default="")
    reject_reason: Mapped[str] = mapped_column(String(300), default="")
    note: Mapped[str] = mapped_column(String(200), default="")                       # system note (e.g. auto delivery needed attention)
    decided_by: Mapped[Optional[int]] = mapped_column(BigInteger)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class SpinDeliveryLog(Base):
    """What was granted and when. Unique (claim, action): a grant can be logged exactly once."""
    __tablename__ = "spin_delivery_logs"
    __table_args__ = (UniqueConstraint("claim_id", "action", name="uq_spin_delivery_claim_action"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    claim_id: Mapped[str] = mapped_column(String(36), index=True)
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")
    actor_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SpinAdminLog(Base):
    __tablename__ = "spin_admin_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    admin_id: Mapped[int] = mapped_column(BigInteger, index=True)
    action: Mapped[str] = mapped_column(String(40))
    entity: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    old_value: Mapped[str] = mapped_column(Text, default="")
    new_value: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class SpinUserLimit(Base):
    """Per-user daily spin limit set by an admin ('' wheel_id = all wheels)."""
    __tablename__ = "spin_user_limits"
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    wheel_id: Mapped[str] = mapped_column(String(36), primary_key=True, default="")
    daily_limit: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(120), default="")
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


TABLES = [SpinSetting, SpinWheel, SpinPrize, SpinRecord, SpinClaim, SpinDeliveryLog, SpinAdminLog, SpinUserLimit]


async def ensure_spin_tables():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[t.__table__ for t in TABLES], checkfirst=True))
