import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, engine


def _now():
    return datetime.now(timezone.utc)


def _id():
    return str(uuid.uuid4())


class MkConfig(Base):
    """Admin-editable settings (prices, discounts, split). Defaults live in market/cfg.py."""
    __tablename__ = "mk_config"
    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[Optional[int]] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class MkAdminAudit(Base):
    """Every admin change: old value, new value, who, when."""
    __tablename__ = "mk_admin_audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    key: Mapped[str] = mapped_column(String(64), index=True)
    old_value: Mapped[Optional[str]] = mapped_column(Text)
    new_value: Mapped[Optional[str]] = mapped_column(Text)
    changed_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class MkEvent(Base):
    """Append-only event log: subscriptions, products, escrow transitions, commission splits, disputes."""
    __tablename__ = "mk_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    actor_id: Mapped[Optional[int]] = mapped_column(BigInteger)
    entity: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    data: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class MkUserDiscount(Base):
    __tablename__ = "mk_user_discount"
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    pct: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(120), default="")
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class MkSubscription(Base):
    """One row per purchase attempt. status: pending -> active -> expired (or cancelled). Price is fixed server-side at creation."""
    __tablename__ = "mk_subscription"
    __table_args__ = (Index("ix_mk_sub_user_status", "user_id", "status"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    plan: Mapped[str] = mapped_column(String(8))                          # monthly | yearly
    status: Mapped[str] = mapped_column(String(10), default="pending")
    list_price: Mapped[int] = mapped_column(Integer)                      # before any discount
    discount_pct: Mapped[int] = mapped_column(Integer, default=0)
    discount_rule: Mapped[str] = mapped_column(String(80), default="none")
    price_stars: Mapped[int] = mapped_column(Integer)
    starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True)
    charge_id: Mapped[Optional[str]] = mapped_column(String(128), unique=True)
    reminded: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class MkProduct(Base):
    __tablename__ = "mk_product"
    __table_args__ = (Index("ix_mk_product_listing", "status", "category"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    seller_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(24))
    price_stars: Mapped[int] = mapped_column(Integer)
    delivery_notes: Mapped[str] = mapped_column(Text, default="")         # private: shown to the buyer only after delivery
    delivery_ref: Mapped[str] = mapped_column(String(500), default="")    # private link / reference
    product_url: Mapped[str] = mapped_column(String(500), default="")     # PUBLIC page of the product (buyers can open it before buying)
    demo_url: Mapped[str] = mapped_column(String(500), default="")        # PUBLIC live demo link
    status: Mapped[str] = mapped_column(String(10), default="active")     # active | paused | removed
    sales: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class MkMedia(Base):
    """Preview media of a product: up to 3 images and 1 video. The bytes live in Telegram (file_id); we only keep the reference."""
    __tablename__ = "mk_media"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    seller_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    product_id: Mapped[Optional[str]] = mapped_column(String(36), index=True)      # NULL until the product is saved
    kind: Mapped[str] = mapped_column(String(8))                                    # image | video
    tg_file_id: Mapped[str] = mapped_column(String(256))
    tg_kind: Mapped[str] = mapped_column(String(10))                                # photo | video | animation
    size: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class MkOrder(Base):
    __tablename__ = "mk_order"
    __table_args__ = (Index("ix_mk_order_status_release", "status", "release_at"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    product_id: Mapped[str] = mapped_column(String(36), ForeignKey("mk_product.id"), index=True)
    buyer_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    seller_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    title_snap: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16), default="PENDING_PAYMENT", index=True)
    gross_stars: Mapped[int] = mapped_column(Integer)
    seller_stars: Mapped[int] = mapped_column(Integer, default=0)
    affiliate_stars: Mapped[int] = mapped_column(Integer, default=0)
    platform_stars: Mapped[int] = mapped_column(Integer, default=0)
    referral_source: Mapped[str] = mapped_column(String(80), default="none")   # "none" or "affiliate:<ref>"
    charge_id: Mapped[Optional[str]] = mapped_column(String(128), unique=True)
    delivery_text: Mapped[str] = mapped_column(Text, default="")
    delivery_ref: Mapped[str] = mapped_column(String(500), default="")         # link, or "doc:<file_id>" / "photo:<file_id>" / "video:<file_id>"
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    release_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    dispute_reason: Mapped[str] = mapped_column(String(500), default="")
    dispute_by: Mapped[Optional[int]] = mapped_column(BigInteger)
    resolution: Mapped[str] = mapped_column(String(24), default="")            # RELEASE_TO_SELLER | REFUND_TO_BUYER
    resolved_by: Mapped[Optional[int]] = mapped_column(BigInteger)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class MkLedger(Base):
    """Auditable money trail. Unique (order, kind) makes releasing an order idempotent."""
    __tablename__ = "mk_ledger"
    __table_args__ = (UniqueConstraint("order_id", "kind", name="uq_mk_ledger_order_kind"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    order_id: Mapped[Optional[str]] = mapped_column(String(36), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger, default=0, index=True)    # 0 = platform
    kind: Mapped[str] = mapped_column(String(12))                              # seller | affiliate | platform | refund | payout
    stars: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class MkAttribution(Base):
    """Which affiliate link a user first arrived through (used for the affiliate window)."""
    __tablename__ = "mk_attribution"
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ref: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


TABLES = [MkConfig, MkAdminAudit, MkEvent, MkUserDiscount, MkSubscription, MkProduct, MkMedia, MkOrder, MkLedger, MkAttribution]


async def ensure_market_tables():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[t.__table__ for t in TABLES], checkfirst=True))
    from sqlalchemy import text as _t                                    # columns added after mk_product first shipped
    for col in ("product_url", "demo_url"):
        try:
            async with engine.begin() as conn:
                await conn.execute(_t(f"ALTER TABLE mk_product ADD COLUMN IF NOT EXISTS {col} VARCHAR(500) NOT NULL DEFAULT ''" if engine.dialect.name == "postgresql"
                                      else f"ALTER TABLE mk_product ADD COLUMN {col} VARCHAR(500) NOT NULL DEFAULT ''"))
        except Exception:
            pass
