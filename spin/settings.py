"""Global wheel settings and the editable notification templates (stored in spin_settings)."""
import re
from sqlalchemy import select

from config import GrowthRules as G
from spin.models import SpinSetting

TEMPLATE_DEFAULTS = {
    "tpl_auto": ("🎉 Congratulations! You Won {prize}. Your Reward Has Been Automatically Added to Your Account.",
                 "🎉 অভিনন্দন! আপনি জিতেছেন {prize}। পুরস্কার স্বয়ংক্রিয়ভাবে আপনার অ্যাকাউন্টে যোগ হয়েছে।"),
    "tpl_manual": ("🎉 Congratulations! You Won {prize}. Your Claim ID: #{claim}. Your Reward Is Waiting for Admin Approval.",
                   "🎉 অভিনন্দন! আপনি জিতেছেন {prize}। আপনার ক্লেইম আইডি: #{claim}। অ্যাডমিন অনুমোদনের অপেক্ষায় আছে।"),
    "tpl_admin_new": ("🎁 New Prize Claim Received. User ID: {user_id}. Prize: {prize}. Claim ID: #{claim}.",) * 2,
    "tpl_approved": ("✅ Your Prize Has Been Approved and Successfully Delivered!", "✅ আপনার পুরস্কার অনুমোদিত হয়েছে এবং সফলভাবে প্রদান করা হয়েছে!"),
    "tpl_rejected": ("❌ Your Prize Claim Has Been Rejected. Reason: {reason}.", "❌ আপনার পুরস্কারের ক্লেইম বাতিল হয়েছে। কারণ: {reason}।"),
    "tpl_expired": ("⌛ Your prize claim #{claim} expired before it was completed.", "⌛ আপনার ক্লেইম #{claim} সম্পন্ন হওয়ার আগেই মেয়াদ শেষ হয়েছে।"),
}
ALLOWED_PLACEHOLDERS = {"prize", "value", "claim", "user_id", "reason", "duration", "wheel", "name"}
_PH = re.compile(r"\{(\w+)\}")


def defaults() -> dict:
    d = {"enabled": "1", "maintenance": "0", "maintenance_msg": "The wheel is being updated. Please try again soon.",
         "global_spin_cost": str(G.SPIN_COST), "global_daily_limit": str(G.SPIN_MAX_PER_DAY), "seeded": "0"}
    d.update({k: "" for k in TEMPLATE_DEFAULTS})      # "" = use the built-in default text
    return d


EDITABLE = {"enabled", "maintenance", "maintenance_msg", "global_spin_cost", "global_daily_limit", *TEMPLATE_DEFAULTS}


class SettingError(ValueError):
    pass


def validate(key: str, value: str) -> str:
    value = (value or "").strip()
    if key not in EDITABLE:
        raise SettingError("unknown setting")
    if key in ("enabled", "maintenance"):
        if value not in ("0", "1"):
            raise SettingError(f"{key} must be 0 or 1")
    elif key == "global_spin_cost":
        if not value.replace(".", "", 1).isdigit() or float(value) < 0 or float(value) > 1e12:
            raise SettingError("spin cost must be a number 0 or more")
    elif key == "global_daily_limit":
        if not value.isdigit() or not 1 <= int(value) <= 1000:
            raise SettingError("daily limit must be 1-1000")
    elif key == "maintenance_msg":
        if len(value) > 200 or "<" in value:
            raise SettingError("message must be under 200 characters, no HTML")
    elif key in TEMPLATE_DEFAULTS and value:
        if len(value) > 500 or "<" in value or ">" in value:
            raise SettingError("template must be under 500 characters, no HTML")
        bad = set(_PH.findall(value)) - ALLOWED_PLACEHOLDERS
        if bad:
            raise SettingError("unknown placeholder(s): " + ", ".join("{" + b + "}" for b in sorted(bad)) + ". Allowed: " + ", ".join("{" + a + "}" for a in sorted(ALLOWED_PLACEHOLDERS)))
    return value


async def load(session) -> dict:
    out = defaults()
    for r in (await session.execute(select(SpinSetting))).scalars().all():
        if r.key in out:
            out[r.key] = r.value
    return out
