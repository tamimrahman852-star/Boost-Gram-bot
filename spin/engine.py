"""Prize selection and probability rules. Pure functions (no database, no network) so they can be tested exhaustively.
The ONLY place a winner is chosen is `select`, on the server, with a cryptographically secure generator."""
import secrets
from decimal import Decimal
from typing import Callable, Dict, List, Optional, Tuple

MILLI = 1000                     # probabilities are stored with 3 decimals; 100% == 100_000 units
TOTAL = 100 * MILLI
TYPES = ("coins", "premium", "seller", "promotion", "gift", "custom", "none")
GRANT_TYPES = ("coins", "premium", "seller", "promotion")          # delivered by the system itself
MANUAL_TYPES = ("gift", "custom")                                  # delivered by a person
REDISTRIBUTE = ("proportional", "no_reward")


def milli(p) -> int:
    return int((Decimal(str(p)) * MILLI).to_integral_value())


def is_active(pr) -> bool:
    return pr.status == "active"


def validate_prize(pr) -> List[str]:
    """Errors for ONE prize (works on ORM rows or simple objects)."""
    e = []
    if pr.ptype not in TYPES:
        e.append("unknown prize type")
    if not 1 <= len((pr.name or "").strip()) <= 60:
        e.append("name must be 1-60 characters")
    if Decimal(str(pr.probability)) < 0 or Decimal(str(pr.probability)) > 100 or milli(pr.probability) / MILLI != float(Decimal(str(pr.probability))):
        e.append("probability must be 0-100 with at most 3 decimals")
    if pr.delivery_mode not in ("auto", "manual"):
        e.append("delivery mode must be auto or manual")
    if pr.ptype == "coins" and Decimal(str(pr.value)) <= 0:
        e.append("coin prizes need a value above 0")
    if pr.ptype in ("premium", "seller", "promotion") and not 1 <= int(pr.duration_days or 0) <= 730:
        e.append("membership / promotion prizes need a duration of 1-730 days")
    for f in ("quantity", "max_winners", "per_user_limit", "claim_expiry_hours"):
        v = getattr(pr, f)
        if v is not None and int(v) < (0 if f == "quantity" else 1):
            e.append(f"{f} must be a positive number or empty")
    color = pr.color or ""
    if not (len(color) in (4, 7) and color.startswith("#") and all(ch in "0123456789abcdefABCDEF" for ch in color[1:])):
        e.append("color must look like #7c3aed")
    return e


def validate_wheel(prizes, publish: bool) -> List[str]:
    """Wheel-level rules. To publish: 2+ active segments and the active probabilities add up to exactly 100%."""
    act = [p for p in prizes if is_active(p)]
    errs = []
    if len(act) > 40:
        errs.append("a wheel can have at most 40 segments")
    if publish:
        if len(act) < 2:
            errs.append("a published wheel needs at least 2 active segments")
        total = sum(milli(p.probability) for p in act)
        if total != TOTAL:
            errs.append(f"active probabilities add up to {total / MILLI:g}%, they must add up to exactly 100%")
    return errs


def eligible(prizes, user_wins: Optional[Dict[str, int]] = None) -> list:
    """Prizes that can be won right now: active, chance above 0, stock left, caps not reached."""
    user_wins = user_wins or {}
    out = []
    for p in prizes:
        if not is_active(p) or milli(p.probability) <= 0:
            continue
        if p.quantity is not None and p.quantity <= 0:
            continue
        if p.max_winners is not None and p.awarded >= p.max_winners:
            continue
        if p.per_user_limit is not None and user_wins.get(p.id, 0) >= p.per_user_limit:
            continue
        out.append(p)
    return out


def weights(prizes, user_wins: Optional[Dict[str, int]] = None, redistribute: str = "proportional") -> List[Tuple[object, int]]:
    """[(prize, weight)] over the prizes that can be won now. Chances of unavailable prizes are shared out as configured:
    proportional = renormalise among the available prizes; no_reward = they go to an available 'No Reward' segment (falls back to proportional)."""
    elig = eligible(prizes, user_wins)
    if not elig:
        return []
    w = [(p, milli(p.probability)) for p in elig]
    if redistribute == "no_reward":
        lost = sum(milli(p.probability) for p in prizes if is_active(p) and p not in elig)
        none = next((i for i, (p, _) in enumerate(w) if p.ptype == "none"), None)
        if lost and none is not None:
            w[none] = (w[none][0], w[none][1] + lost)
    return w


def select(w: List[Tuple[object, int]], rand: Callable[[int], int] = secrets.randbelow):
    """Cryptographically secure weighted draw. Returns the prize (or None when nothing can be won)."""
    total = sum(x for _, x in w)
    if total <= 0:
        return None
    roll = rand(total)
    for p, x in w:
        if roll < x:
            return p
        roll -= x
    return w[-1][0]


def snapshot(w: List[Tuple[object, int]]) -> dict:
    """The exact odds used for one draw (stored with the spin for auditing)."""
    total = sum(x for _, x in w) or 1
    return {"total_units": total, "odds": [{"prize": p.id, "name": p.name, "pct": round(x / total * 100, 4)} for p, x in w]}


def simulate(prizes, n: int, redistribute: str = "proportional", rand: Callable[[int], int] = secrets.randbelow) -> dict:
    """Admin preview: n virtual spins on a copy of the stock (nothing is saved). Shows the real distribution including stock effects."""
    class _P:  # light copy
        def __init__(self, p):
            self.__dict__.update({k: getattr(p, k) for k in ("id", "name", "ptype", "probability", "quantity", "max_winners", "per_user_limit", "awarded", "status")})
    ps = [_P(p) for p in prizes]
    counts = {p.id: 0 for p in ps}
    none_left = 0
    for _ in range(n):
        pick = select(weights(ps, None, redistribute), rand)
        if pick is None:
            none_left += 1
            continue
        counts[pick.id] += 1
        pick.awarded += 1
        if pick.quantity is not None:
            pick.quantity -= 1
    return {"spins": n, "unservable": none_left, "results": [{"id": p.id, "name": p.name, "wins": counts[p.id], "pct": round(counts[p.id] / n * 100, 3) if n else 0} for p in ps]}
