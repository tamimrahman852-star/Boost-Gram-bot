"""Credit a Telegram Stars top-up by hand (recovery). Same bookkeeping as the normal top-up (stars_payments row + STAR_TOPUP
transaction) and the same protection: a charge id can be recorded only once, so running the command twice credits nothing twice."""
import re
from decimal import Decimal

from sqlalchemy import select

from config import BusinessRules
from database import StarsPayment, Transaction, TransactionType, User, redis_client

_CHARGE = re.compile(r"^[A-Za-z0-9_\-=.]{8,512}$")


class RecoveryError(ValueError):
    pass


async def credit(session, uid: int, stars: int, charge_id: str, coins=None) -> tuple:
    """Returns (coins_credited, new_balance). `coins` defaults to stars x the current rate; pass the amount that was promised
    when the payment was made if the rate has changed since."""
    if not _CHARGE.match(charge_id or ""):
        raise RecoveryError("The charge id looks wrong (8-512 letters, digits, - _ = .).")
    if not 1 <= int(stars) <= 10000:
        raise RecoveryError("Stars must be 1-10000.")
    coins = Decimal(str(coins)) if coins is not None else Decimal(int(stars)) * BusinessRules.STAR_TO_COIN_RATE
    if coins <= 0 or coins > Decimal(int(stars)) * 100000:
        raise RecoveryError("The coin amount looks wrong for that many Stars.")
    if (await session.execute(select(StarsPayment.id).where(StarsPayment.charge_id == charge_id))).first():
        raise RecoveryError("This charge was already credited. Nothing was changed.")
    user = (await session.execute(select(User).where(User.id == uid).with_for_update())).scalar_one_or_none()
    if not user:
        raise RecoveryError("Unknown user id.")
    session.add(StarsPayment(user_id=uid, charge_id=charge_id, stars=int(stars), coins=coins))
    user.balance += coins
    session.add(Transaction(user_id=uid, amount=coins, type=TransactionType.STAR_TOPUP, description=f"{stars} Stars (recovered)", reference_id=charge_id[:36],
                            reference_type="stars", balance_after=user.balance))
    await session.flush()
    await redis_client.set(f"paid:{charge_id}", "1")        # the normal handler will also ignore a replay of this charge
    return coins, user.balance
