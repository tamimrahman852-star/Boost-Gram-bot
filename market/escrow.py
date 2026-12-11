"""Escrow rules: allowed state transitions and the commission split. Pure functions, easy to test."""
STATES = ("PENDING_PAYMENT", "IN_ESCROW", "DELIVERED", "COMPLETED", "DISPUTED", "REFUNDED", "CANCELLED")
TRANSITIONS = {
    "PENDING_PAYMENT": {"IN_ESCROW", "CANCELLED"},
    "IN_ESCROW": {"DELIVERED", "DISPUTED", "REFUNDED"},
    "DELIVERED": {"COMPLETED", "DISPUTED"},
    "DISPUTED": {"COMPLETED", "REFUNDED"},
    "COMPLETED": set(), "REFUNDED": set(), "CANCELLED": set(),
}


def can(frm: str, to: str) -> bool:
    return to in TRANSITIONS.get(frm, set())


def split(gross: int, affiliate: bool, seller_pct: int = 80, affiliate_pct: int = 15) -> dict:
    """Default 80 / 15 / 5 with an affiliate, 80 / 0 / 20 without. Whole Stars: the seller and affiliate shares are rounded down and
    the platform keeps the remainder, so the three parts always add up to the gross amount exactly."""
    seller = gross * seller_pct // 100
    aff = gross * affiliate_pct // 100 if affiliate else 0
    return {"seller": seller, "affiliate": aff, "platform": gross - seller - aff}
