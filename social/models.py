import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, engine


def _now():
    return datetime.now(timezone.utc)


class SocialAccount(Base):
    """One account the user connected with OAuth. Tokens are stored encrypted (see crypto.py)."""
    __tablename__ = "social_accounts"
    __table_args__ = (UniqueConstraint("user_id", "provider", "external_id", name="uq_social_user_provider_ext"),
                      Index("ix_social_status_sync", "status", "last_sync_at"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    provider: Mapped[str] = mapped_column(String(16))                      # youtube | facebook | instagram
    external_id: Mapped[str] = mapped_column(String(64))                   # channel id / page id / instagram id
    provider_user_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)   # Meta user id (for the data-deletion callback)
    name: Mapped[str] = mapped_column(String(255))
    username: Mapped[Optional[str]] = mapped_column(String(128))
    access_token_enc: Mapped[str] = mapped_column(Text)
    refresh_token_enc: Mapped[Optional[str]] = mapped_column(Text)
    token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    scopes: Mapped[Optional[str]] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default="active")       # active | needs_reauth
    last_error: Mapped[Optional[str]] = mapped_column(String(200))
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SocialSnapshot(Base):
    """One row per account per day: the audience size and the 28-day reach/views the provider reported."""
    __tablename__ = "social_snapshots"
    __table_args__ = (UniqueConstraint("account_id", "day", name="uq_snapshot_account_day"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    account_id: Mapped[str] = mapped_column(String(36), ForeignKey("social_accounts.id", ondelete="CASCADE"), index=True)
    day: Mapped[str] = mapped_column(String(10))                            # YYYY-MM-DD (UTC)
    followers: Mapped[int] = mapped_column(Integer, default=0)
    views: Mapped[int] = mapped_column(Integer, default=0)                  # views / reach of the last 28 days
    posts: Mapped[int] = mapped_column(Integer, default=0)
    extra: Mapped[Optional[str]] = mapped_column(Text)                      # json: daily series + top content


class SocialLink(Base):
    """A channel / page the user added by pasting its public link (no login needed). `code` powers the tracked link /go/<code>."""
    __tablename__ = "social_links"
    __table_args__ = (UniqueConstraint("user_id", "url", name="uq_link_user_url"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    provider: Mapped[str] = mapped_column(String(16))                      # youtube | facebook | instagram | other
    url: Mapped[str] = mapped_column(String(500))                          # normalised public link (https only, allow-listed hosts)
    external_id: Mapped[Optional[str]] = mapped_column(String(64))         # YouTube channel id when resolved
    name: Mapped[str] = mapped_column(String(255))
    username: Mapped[Optional[str]] = mapped_column(String(128))
    has_stats: Mapped[bool] = mapped_column(Integer, default=0)            # 1 when public numbers can be read (YouTube + API key)
    base_followers: Mapped[Optional[int]] = mapped_column(Integer)         # audience size the day it was added
    clicks_total: Mapped[int] = mapped_column(Integer, default=0)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[Optional[str]] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SocialLinkSnapshot(Base):
    """Public audience numbers of a link, one row per day."""
    __tablename__ = "social_link_snapshots"
    __table_args__ = (UniqueConstraint("link_id", "day", name="uq_linksnap_link_day"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    link_id: Mapped[str] = mapped_column(String(36), ForeignKey("social_links.id", ondelete="CASCADE"), index=True)
    day: Mapped[str] = mapped_column(String(10))
    followers: Mapped[int] = mapped_column(Integer, default=0)
    views: Mapped[int] = mapped_column(Integer, default=0)                  # lifetime public views
    posts: Mapped[int] = mapped_column(Integer, default=0)


class SocialLinkDay(Base):
    """Clicks that went through the tracked link, per day. `uniques` = distinct visitors (one per visitor per day)."""
    __tablename__ = "social_link_days"
    __table_args__ = (UniqueConstraint("link_id", "day", "src", name="uq_linkday_link_day_src"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    link_id: Mapped[str] = mapped_column(String(36), ForeignKey("social_links.id", ondelete="CASCADE"), index=True)
    day: Mapped[str] = mapped_column(String(10))
    src: Mapped[str] = mapped_column(String(24), default="")                # optional ?s= label (campaign / placement)
    clicks: Mapped[int] = mapped_column(Integer, default=0)
    uniques: Mapped[int] = mapped_column(Integer, default=0)


class SocialBio(Base):
    """Optional public link-in-bio page (/b/<slug>): the owner's added links as buttons, each one click-tracked."""
    __tablename__ = "social_bios"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    slug: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(80), default="")
    enabled: Mapped[bool] = mapped_column(Integer, default=1)
    theme: Mapped[str] = mapped_column(String(12), default="auto")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SocialWatch(Base):
    """A public YouTube channel a user follows to compare growth (public numbers through the official API only)."""
    __tablename__ = "social_watch"
    __table_args__ = (UniqueConstraint("user_id", "external_id", name="uq_watch_user_channel"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    external_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(String(500))
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SocialWatchSnapshot(Base):
    __tablename__ = "social_watch_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    watch_id: Mapped[str] = mapped_column(String(36), ForeignKey("social_watch.id", ondelete="CASCADE"), index=True)
    day: Mapped[str] = mapped_column(String(10))
    followers: Mapped[int] = mapped_column(Integer, default=0)
    views: Mapped[int] = mapped_column(Integer, default=0)


class SocialCollab(Base):
    """Opt-in to be matched with similar creators. Nothing about the person is shown until BOTH sides accept an intro."""
    __tablename__ = "social_collab"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    link_id: Mapped[str] = mapped_column(String(36))
    niche: Mapped[str] = mapped_column(String(24))
    slug: Mapped[str] = mapped_column(String(10), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SocialCollabReq(Base):
    __tablename__ = "social_collab_req"
    __table_args__ = (UniqueConstraint("from_uid", "to_uid", name="uq_collab_pair"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    from_uid: Mapped[int] = mapped_column(BigInteger, index=True)
    to_uid: Mapped[int] = mapped_column(BigInteger, index=True)
    status: Mapped[str] = mapped_column(String(10), default="pending")     # pending | accepted | declined
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


async def ensure_social_tables():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(
            c, tables=[SocialAccount.__table__, SocialSnapshot.__table__, SocialLink.__table__,
                       SocialLinkSnapshot.__table__, SocialLinkDay.__table__, SocialBio.__table__, SocialWatch.__table__,
                       SocialWatchSnapshot.__table__, SocialCollab.__table__, SocialCollabReq.__table__], checkfirst=True))
    from sqlalchemy import text as _t
    try:                                                       # theme column added after the bio table first shipped
        async with engine.begin() as conn:
            await conn.execute(_t("ALTER TABLE social_bios ADD COLUMN IF NOT EXISTS theme VARCHAR(12) DEFAULT 'auto'" if engine.dialect.name == "postgresql" else "ALTER TABLE social_bios ADD COLUMN theme VARCHAR(12) DEFAULT 'auto'"))
    except Exception:
        pass
