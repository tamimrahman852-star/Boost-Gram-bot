from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from config import ADMIN_IDS, logger
from billing import stars as stars_billing

router = Router()


@router.message(Command("stars_credit"))
async def stars_credit(message: Message, command: CommandObject, session):
    """Admin: /stars_credit <user_id> <stars> <charge_id> [coins]  (credits a Stars top-up that failed to record)"""
    if message.from_user.id not in ADMIN_IDS:
        return
    a = (command.args or "").split()
    if len(a) not in (3, 4) or not a[0].isdigit() or not a[1].isdigit() or (len(a) == 4 and not a[3].isdigit()):
        return await message.answer("Usage: /stars_credit user_id stars charge_id [coins]\nIf the exchange rate changed since the payment, give the coins that were promised at that time.")
    try:
        coins, bal = await stars_billing.credit(session, int(a[0]), int(a[1]), a[2], int(a[3]) if len(a) == 4 else None)
        await session.commit()
    except stars_billing.RecoveryError as e:
        await session.rollback()
        return await message.answer(f"❌ {e}")
    except Exception:
        await session.rollback()
        logger.exception("stars_credit failed")
        return await message.answer("❌ Could not credit (see the server log).")
    await message.answer(f"✅ Credited {coins:,.0f} GRAM to {a[0]} (balance {bal:,.0f}). Recorded once; repeating the command changes nothing.")
    try:
        await message.bot.send_message(int(a[0]), f"✅ Your Stars payment was added: +{coins:,.0f} GRAM. Thank you for your patience!")
    except Exception:
        pass
