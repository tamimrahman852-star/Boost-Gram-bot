"""Admin-editable marketplace settings. Every value is validated, and every change is written to the admin audit log."""
import json
from datetime import date, datetime, timezone
from typing import Optional, Tuple

from sqlalchemy import select

from market.models import MkAdminAudit, MkConfig
from market.events import log_event

# key: (default, kind, min, max)
SPEC = {
    "base_monthly_stars": ("500", "int", 1, 100000),
    "yearly_discount_pct": ("30", "int", 0, 90),
    "new_user_discount_pct": ("0", "int", 0, 90),
    "renewal_discount_pct": ("0", "int", 0, 90),
    "promo_discount_pct": ("0", "int", 0, 90),
    "promo_start": ("", "date", 0, 0),
    "promo_end": ("", "date", 0, 0),
    "promo_month": ("0", "int", 0, 12),                 # alternative rule: active during this calendar month (0 = off)
    "discount_rule": ("highest", "enum:highest,stack", 0, 0),
    "max_discount_pct": ("90", "int", 0, 95),           # cap when discount_rule = stack
    "seller_pct": ("80", "int", 1, 99),
    "affiliate_pct": ("15", "int", 0, 98),
    "affiliate_window_days": ("30", "int", 0, 365),
    "affiliate_param_prefix": ("aff_", "str", 0, 0),
    "auto_release_hours": ("72", "int", 0, 720),        # 0 = never auto-release
    "renewal_reminder_days": ("3", "int", 1, 30),
    "min_product_stars": ("1", "int", 1, 100000),
    "max_product_stars": ("10000", "int", 1, 100000),
    "max_products_per_seller": ("50", "int", 1, 500),
}
DEFAULTS = {k: v[0] for k, v in SPEC.items()}


class CfgError(ValueError):
    pass


async def all_values(session) -> dict:
    rows = (await session.execute(select(MkConfig))).scalars().all()
    out = dict(DEFAULTS)
    out.update({r.key: r.value for r in rows if r.key in SPEC})
    return out


def as_int(cfg: dict, key: str) -> int:
    try:
        return int(cfg.get(key, DEFAULTS[key]))
    except (TypeError, ValueError):
        return int(DEFAULTS[key])


def validate(key: str, raw: str, current: Optional[dict] = None) -> str:
    if key not in SPEC:
        raise CfgError("unknown setting: " + key)
    _, kind, lo, hi = SPEC[key]
    raw = (raw or "").strip()
    if kind == "int":
        if not raw.lstrip("-").isdigit():
            raise CfgError(f"{key} must be a whole number")
        n = int(raw)
        if not lo <= n <= hi:
            raise CfgError(f"{key} must be between {lo} and {hi}")
        raw = str(n)
    elif kind == "date":
        if raw and raw.lower() != "off":
            try:
                date.fromisoformat(raw)
            except ValueError:
                raise CfgError(f"{key} must be a date like 2026-12-31 (or 'off')")
        else:
            raw = ""
    elif kind.startswith("enum:"):
        if raw not in kind[5:].split(","):
            raise CfgError(f"{key} must be one of {kind[5:]}")
    elif kind == "str":
        if not raw or len(raw) > 16 or not raw.replace("_", "").isalnum():
            raise CfgError(f"{key} must be 1-16 letters/digits/underscores")
    if current is not None:                              # cross-field rules
        merged = {**current, key: raw}
        if as_int(merged, "seller_pct") + as_int(merged, "affiliate_pct") > 100:
            raise CfgError("seller_pct + affiliate_pct cannot exceed 100")
        if as_int(merged, "min_product_stars") > as_int(merged, "max_product_stars"):
            raise CfgError("min_product_stars cannot exceed max_product_stars")
    return raw


async def set_value(session, key: str, raw: str, actor: int) -> Tuple[str, str]:
    """Validate, store, audit. Returns (old, new). The caller commits."""
    cur = await all_values(session)
    new = validate(key, raw, cur)
    old = cur.get(key, "")
    row = await session.get(MkConfig, key)
    if row:
        row.value, row.updated_by, row.updated_at = new, actor, datetime.now(timezone.utc)
    else:
        session.add(MkConfig(key=key, value=new, updated_by=actor))
    session.add(MkAdminAudit(key=key, old_value=old, new_value=new, changed_by=actor))
    await log_event(session, "CONFIG_CHANGED", actor, "config", key[:36], {"old": old, "new": new})
    return old, new
