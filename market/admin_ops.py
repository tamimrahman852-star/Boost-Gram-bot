"""Admin dispute resolution, shared by the bot buttons and the Mini App API."""
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

from market import service as svc
from market.models import MkOrder


async def resolve_dispute(session, bot: Bot, order_id: str, action: str, admin_id: int) -> MkOrder:
    """action: RELEASE_TO_SELLER | REFUND_TO_BUYER. On any failure nothing changes and the order stays DISPUTED."""
    if action == "RELEASE_TO_SELLER":
        o = await svc.resolve_release(session, order_id, admin_id)
        await session.commit()
        return o
    if action != "REFUND_TO_BUYER":
        raise svc.MarketError("invalid", "Unknown action")
    o = await svc.begin_refund(session, order_id)
    try:
        await bot.refund_star_payment(user_id=o.buyer_id, telegram_payment_charge_id=o.charge_id)
    except TelegramBadRequest as e:
        if "ALREADY_REFUNDED" not in str(e).upper():
            raise
    o = await svc.finish_refund(session, order_id, admin_id)
    await session.commit()
    return o
