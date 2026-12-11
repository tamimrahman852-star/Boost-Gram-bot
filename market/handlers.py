"""Marketplace in the bot chat: keyboard buttons, inline buttons, Stars payments, delivery, disputes and the admin menu.
Registered BEFORE the older routers and only reacts to its own payloads (invoice payload "mkt:..."), callbacks ("mk:...") and
texts, so every existing handler (including the GRAM top-up payments) keeps working unchanged."""
import json
from datetime import datetime, timezone

from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, InputMediaPhoto, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, LabeledPrice, Message, PreCheckoutQuery,
                           WebAppInfo)
from sqlalchemy import func, select

from config import ADMIN_IDS, PUBLIC_URL, WEBAPP_URL, logger
from database import AsyncSessionLocal, User
from helpers import esc
from i18n import L
from market import cfg, legal, pricing, service as svc
from market.models import MkEvent, MkLedger, MkMedia, MkOrder, MkProduct, MkSubscription

router = Router()
BTN_MARKET, BTN_PREMIUM = "🛍 Marketplace", "⭐ Premium Seller"
PAGE = 5
STATUS = {"PENDING_PAYMENT": ("⏳ অপেক্ষমাণ পেমেন্ট", "⏳ Awaiting payment"), "IN_ESCROW": ("🔒 এসক্রোতে", "🔒 In escrow"), "DELIVERED": ("📦 ডেলিভার হয়েছে", "📦 Delivered"),
          "COMPLETED": ("✅ সম্পন্ন", "✅ Completed"), "DISPUTED": ("⚠️ বিতর্কে", "⚠️ Disputed"), "REFUNDED": ("↩️ রিফান্ড", "↩️ Refunded"), "CANCELLED": ("❌ বাতিল", "❌ Cancelled")}


class Deliver(StatesGroup):
    waiting = State()


class Dispute(StatesGroup):
    waiting = State()


class AddProduct(StatesGroup):
    title = State()
    desc = State()
    cat = State()
    price = State()
    notes = State()
    ref = State()


async def _lang(session, uid: int) -> str:
    return (await session.execute(select(User.language).where(User.id == uid))).scalar() or "en"


def _st(status: str, lang: str) -> str:
    bn, en = STATUS.get(status, (status, status))
    return L(lang, bn, en)


def _app_btn(lang: str, tab: str = "market", label: str = ""):
    if not WEBAPP_URL.startswith("https://"):
        return None
    return Btn(text=label or L(lang, "🚀 মিনি অ্যাপ", "🚀 Mini App"), web_app=WebAppInfo(url=WEBAPP_URL.rstrip("/") + f"/?tab={tab}"))


def _legal_url(page: str) -> str:
    base = WEBAPP_URL.rstrip("/") if WEBAPP_URL else PUBLIC_URL
    return f"{base}/{page}.html" if WEBAPP_URL else f"{base}/{page}"


async def _send_or_edit(target, text: str, kb: Kb = None):
    try:
        if isinstance(target, CallbackQuery):
            await target.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        else:
            await target.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    except TelegramBadRequest:
        if isinstance(target, CallbackQuery):
            await target.message.answer(text, reply_markup=kb, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


# ---------------------------------------------------------------------------------------------------------- hub
async def hub(target, session, uid: int):
    lang = await _lang(session, uid)
    rows = [[Btn(text=L(lang, "🛒 ব্রাউজ", "🛒 Browse"), callback_data="mk:b:all:0"), Btn(text=L(lang, "📦 আমার অর্ডার", "📦 My Orders"), callback_data="mk:o:b:0")],
            [Btn(text=L(lang, "⭐ প্রিমিয়াম সেলার", "⭐ Premium Seller"), callback_data="mk:prem"), Btn(text=L(lang, "🏪 আমার পণ্য", "🏪 My Products"), callback_data="mk:mine:0")],
            [Btn(text=L(lang, "📜 শর্তাবলী ও গোপনীয়তা", "📜 Terms & Privacy"), callback_data="mk:legal")]]
    a = _app_btn(lang)
    if a:
        rows.append([a])
    if uid in ADMIN_IDS:
        rows.append([Btn(text="🛠 Admin", callback_data="mk:ad")])
    await _send_or_edit(target, L(lang, "🛍 <b>মার্কেটপ্লেস</b>\nডিজিটাল পণ্য কিনুন, Stars দিয়ে নিরাপদ এসক্রোতে।", "🛍 <b>Marketplace</b>\nBuy digital products with Stars, protected by escrow."), Kb(inline_keyboard=rows))


@router.message(Command("market"))
@router.message(F.text == BTN_MARKET)
async def cmd_market(message: Message, session, state: FSMContext):
    await state.clear()
    await hub(message, session, message.from_user.id)


@router.message(Command("premium"))
@router.message(F.text == BTN_PREMIUM)
async def cmd_premium(message: Message, session, state: FSMContext):
    await state.clear()
    await premium_screen(message, session, message.from_user.id)


@router.message(Command("myorders"))
async def cmd_orders(message: Message, session):
    await orders_screen(message, session, message.from_user.id, "b", 0)


# ---------------------------------------------------------------------------------------------------------- affiliate attribution
@router.message(CommandStart())
async def track_affiliate(message: Message, command: CommandObject):
    """Records which affiliate link a user first came through, then lets the normal /start handler run unchanged."""
    try:
        arg = (command.args or "").strip()
        async with AsyncSessionLocal() as s:
            prefix = (await cfg.all_values(s)).get("affiliate_param_prefix", "aff_")
            if arg.startswith(prefix) and len(arg) > len(prefix):
                if await svc.record_attribution(s, message.from_user.id, arg[len(prefix):]):
                    await s.commit()
    except Exception:
        logger.exception("affiliate tracking failed")
    raise SkipHandler


# ---------------------------------------------------------------------------------------------------------- premium
async def premium_screen(target, session, uid: int):
    lang = await _lang(session, uid)
    sub = await svc.active_sub(session, uid)
    mq, yq = await pricing.quote(session, uid, "monthly"), await pricing.quote(session, uid, "yearly")

    def line(q, name):
        d = f" (−{q['discount_pct']}% · {q['discount_rule']})" if q["discount_pct"] else ""
        return f"• {name}: <b>{q['price']:,}</b> ⭐{d}"
    head = (L(lang, f"✅ সক্রিয়, মেয়াদ: <b>{svc.aware(sub.expires_at):%Y-%m-%d}</b>", f"✅ Active until <b>{svc.aware(sub.expires_at):%Y-%m-%d}</b>") if sub
            else L(lang, "❌ সক্রিয় নয়। পণ্য বিক্রি করতে প্রিমিয়াম সেলার হোন।", "❌ Not active. Become a Premium Seller to list products."))
    bal = await svc.seller_balance(session, uid)
    text = (L(lang, "⭐ <b>প্রিমিয়াম সেলার</b>\n\n", "⭐ <b>Premium Seller</b>\n\n") + head + "\n\n" + line(mq, L(lang, "মাসিক (৩০ দিন)", "Monthly (30 days)")) + "\n" + line(yq, L(lang, "বার্ষিক (৩৬৫ দিন)", "Yearly (365 days)"))
            + (L(lang, f"\n\n💰 সেলার ব্যালেন্স: <b>{bal:,}</b> ⭐", f"\n\n💰 Seller balance: <b>{bal:,}</b> ⭐") if bal else ""))
    kb = Kb(inline_keyboard=[[Btn(text=L(lang, f"মাসিক · {mq['price']:,}⭐", f"Monthly · {mq['price']:,}⭐"), callback_data="mk:sub:monthly"),
                              Btn(text=L(lang, f"বার্ষিক · {yq['price']:,}⭐", f"Yearly · {yq['price']:,}⭐"), callback_data="mk:sub:yearly")],
                             [Btn(text=L(lang, "⬅️ মার্কেটপ্লেস", "⬅️ Marketplace"), callback_data="mk:home")]])
    await _send_or_edit(target, text, kb)


async def send_sub_invoice(bot: Bot, chat_id: int, session, uid: int, plan: str):
    sub = await svc.create_sub_intent(session, uid, plan)
    await session.commit()
    lang = await _lang(session, uid)
    title = L(lang, "প্রিমিয়াম সেলার · " + ("মাসিক" if plan == "monthly" else "বার্ষিক"), "Premium Seller · " + plan.capitalize())
    await bot.send_invoice(chat_id, title=title[:32], description=L(lang, "পণ্য তালিকাভুক্ত করার অনুমতি।", "Permission to list digital products."),
                           payload=f"mkt:s:{sub.id}", provider_token="", currency="XTR", prices=[LabeledPrice(label=title[:30], amount=sub.price_stars)])


# ---------------------------------------------------------------------------------------------------------- browse / product
async def browse_screen(target, session, uid: int, cat: str, page: int):
    lang = await _lang(session, uid)
    items = await svc.visible_products(session, "" if cat == "all" else cat, limit=PAGE + 1, offset=page * PAGE)
    more = len(items) > PAGE
    rows = [[Btn(text=f"{p.title[:34]} · {p.price_stars:,}⭐", callback_data=f"mk:p:{p.id}")] for p in items[:PAGE]]
    nav = []
    if page > 0:
        nav.append(Btn(text="◀️", callback_data=f"mk:b:{cat}:{page - 1}"))
    if more:
        nav.append(Btn(text="▶️", callback_data=f"mk:b:{cat}:{page + 1}"))
    if nav:
        rows.append(nav)
    cats = [Btn(text=("• " if c == cat else "") + c.capitalize(), callback_data=f"mk:b:{c}:0") for c in ("all",) + svc.CATEGORIES]
    rows += [cats[i:i + 3] for i in range(0, len(cats), 3)]
    rows.append([Btn(text=L(lang, "⬅️ মার্কেটপ্লেস", "⬅️ Marketplace"), callback_data="mk:home")])
    await _send_or_edit(target, L(lang, "🛒 <b>পণ্য</b>" if items else "🛒 <b>পণ্য</b>\nএখনো কোনো পণ্য নেই।", "🛒 <b>Products</b>" if items else "🛒 <b>Products</b>\nNothing here yet."), Kb(inline_keyboard=rows))


async def product_screen(target, session, uid: int, pid: str):
    lang = await _lang(session, uid)
    p = await session.get(MkProduct, pid)
    if not p or p.status != "active" or not await svc.is_premium(session, p.seller_id):
        return await _send_or_edit(target, L(lang, "এই পণ্যটি এখন পাওয়া যাচ্ছে না।", "This product is not available."), Kb(inline_keyboard=[[Btn(text="⬅️", callback_data="mk:b:all:0")]]))
    text = (f"🛍 <b>{esc(p.title)}</b>\n{esc(p.category)} · ⭐ {p.price_stars:,} · {L(lang, 'বিক্রি', 'sold')} {p.sales}\n\n{esc(p.description)}\n\n"
            + L(lang, "🔒 পেমেন্ট এসক্রোতে থাকে; আপনি ডেলিভারি নিশ্চিত করলে সেলার পান।", "🔒 Payment is held in escrow until you confirm delivery."))
    media = (await svc.media_for(session, [p.id])).get(p.id, [])
    rows = []
    if media:
        ni, nv = sum(m.kind == "image" for m in media), sum(m.kind == "video" for m in media)
        rows.append([Btn(text=L(lang, f"🖼 দেখুন ({ni} ছবি" + (", ১ ভিডিও" if nv else "") + ")", f"🖼 Preview ({ni} photo{'s' if ni != 1 else ''}" + (", 1 video" if nv else "") + ")"), callback_data=f"mk:med:{p.id}")])
    links = [Btn(text=L(lang, "🔗 প্রোডাক্ট পেজ", "🔗 Product page"), url=p.product_url)] if p.product_url else []
    links += [Btn(text=L(lang, "▶️ লাইভ ডেমো", "▶️ Live demo"), url=p.demo_url)] if p.demo_url else []
    if links:
        rows.append(links)
        text += L(lang, "\n\n⚠️ বাইরের লিংক সেলারের; নিজের ঝুঁকিতে খুলুন।", "\n\n⚠️ Links are provided by the seller; open them at your own risk.")
    rows += [[Btn(text=L(lang, f"🛒 কিনুন · {p.price_stars:,}⭐", f"🛒 Buy · {p.price_stars:,}⭐"), callback_data=f"mk:buy:{p.id}")] if p.seller_id != uid else
             [Btn(text=L(lang, "এটি আপনার পণ্য", "This is your product"), callback_data="mk:noop")],
             [Btn(text="⬅️", callback_data="mk:b:all:0")]]
    await _send_or_edit(target, text, Kb(inline_keyboard=rows))


async def send_order_invoice(bot: Bot, chat_id: int, session, uid: int, pid: str):
    o = await svc.create_order(session, uid, pid)
    await session.commit()
    p = await session.get(MkProduct, pid)
    lang = await _lang(session, uid)
    await bot.send_invoice(chat_id, title=p.title[:32], description=(p.description or p.title)[:255], payload=f"mkt:o:{o.id}", provider_token="", currency="XTR",
                           prices=[LabeledPrice(label=p.title[:30], amount=o.gross_stars)])
    await bot.send_message(chat_id, L(lang, "🔒 পেমেন্ট এসক্রোতে থাকবে। ডেলিভারির পর নিশ্চিত করলে সেলার পাবেন।", "🔒 Your payment will be held in escrow until you confirm delivery."))


# ---------------------------------------------------------------------------------------------------------- orders
def _order_text(o: MkOrder, lang: str, uid: int) -> str:
    buyer = o.buyer_id == uid
    t = f"🧾 <b>{esc(o.title_snap)}</b>\n#{o.id[:8]} · {_st(o.status, lang)}\n⭐ {o.gross_stars:,}"
    if o.status in ("COMPLETED", "REFUNDED") or not buyer:
        if not buyer and o.status in ("IN_ESCROW", "DELIVERED", "COMPLETED", "DISPUTED"):
            t += L(lang, f" · আপনার অংশ: {o.seller_stars:,}⭐", f" · your share: {o.seller_stars:,}⭐")
    if buyer and o.status in ("DELIVERED", "COMPLETED", "DISPUTED") and (o.delivery_text or o.delivery_ref):
        t += "\n\n📦 " + esc(o.delivery_text) + (f"\n🔗 {esc(o.delivery_ref)}" if o.delivery_ref.startswith("http") else "")
    if o.status == "DELIVERED" and o.release_at and buyer:
        t += L(lang, f"\n\n⏱ নিশ্চিত না করলে {svc.aware(o.release_at):%Y-%m-%d %H:%M} UTC তে পেমেন্ট ছাড়া হবে।", f"\n\n⏱ Payment auto-releases at {svc.aware(o.release_at):%Y-%m-%d %H:%M} UTC unless you act.")
    if o.dispute_reason:
        t += "\n\n⚠️ " + esc(o.dispute_reason)
    return t


def _order_kb(o: MkOrder, lang: str, uid: int, is_admin: bool = False) -> Kb:
    rows = []
    if o.buyer_id == uid:
        if o.status == "DELIVERED":
            rows.append([Btn(text=L(lang, "✅ নিশ্চিত করে পেমেন্ট ছাড়ুন", "✅ Confirm & release"), callback_data=f"mk:conf:{o.id}")])
        if o.status in ("IN_ESCROW", "DELIVERED"):
            rows.append([Btn(text=L(lang, "⚠️ বিতর্ক খুলুন", "⚠️ Open dispute"), callback_data=f"mk:disp:{o.id}")])
        if o.delivery_ref.startswith(("doc:", "photo:", "video:", "audio:")) and o.status in ("DELIVERED", "COMPLETED", "DISPUTED"):
            rows.append([Btn(text=L(lang, "📎 ফাইল নিন", "📎 Get file"), callback_data=f"mk:file:{o.id}")])
    if o.seller_id == uid and o.status == "IN_ESCROW":
        rows.append([Btn(text=L(lang, "📦 ডেলিভারি দিন", "📦 Deliver"), callback_data=f"mk:dlv:{o.id}")])
    if is_admin and o.status == "DISPUTED":
        rows.append([Btn(text="💸 Release to seller", callback_data=f"mk:rs:R:{o.id}"), Btn(text="↩️ Refund buyer", callback_data=f"mk:rs:F:{o.id}")])
    rows.append([Btn(text="⬅️", callback_data="mk:o:b:0")])
    return Kb(inline_keyboard=rows)


async def orders_screen(target, session, uid: int, role: str, page: int):
    lang = await _lang(session, uid)
    col = MkOrder.buyer_id if role == "b" else MkOrder.seller_id
    rows_ = (await session.execute(select(MkOrder).where(col == uid, MkOrder.status != "PENDING_PAYMENT").order_by(MkOrder.created_at.desc()).limit(PAGE + 1).offset(page * PAGE))).scalars().all()
    rows = [[Btn(text=f"{_st(o.status, lang)[:2]} {o.title_snap[:28]} · {o.gross_stars:,}⭐", callback_data=f"mk:od:{o.id}")] for o in rows_[:PAGE]]
    nav = ([Btn(text="◀️", callback_data=f"mk:o:{role}:{page - 1}")] if page else []) + ([Btn(text="▶️", callback_data=f"mk:o:{role}:{page + 1}")] if len(rows_) > PAGE else [])
    if nav:
        rows.append(nav)
    rows.append([Btn(text=("• " if role == "b" else "") + L(lang, "ক্রয়", "Purchases"), callback_data="mk:o:b:0"), Btn(text=("• " if role == "s" else "") + L(lang, "বিক্রয়", "Sales"), callback_data="mk:o:s:0")])
    rows.append([Btn(text=L(lang, "⬅️ মার্কেটপ্লেস", "⬅️ Marketplace"), callback_data="mk:home")])
    await _send_or_edit(target, L(lang, "📦 <b>আমার অর্ডার</b>" + ("" if rows_ else "\nএখনো কিছু নেই।"), "📦 <b>My orders</b>" + ("" if rows_ else "\nNothing yet.")), Kb(inline_keyboard=rows))


async def _notify(bot: Bot, uid: int, text: str, kb: Kb = None):
    try:
        await bot.send_message(uid, text, reply_markup=kb, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    except Exception:
        pass                                                      # user blocked the bot etc.


async def send_delivery_to_buyer(bot: Bot, o: MkOrder, lang: str):
    kb = Kb(inline_keyboard=[[Btn(text=L(lang, "✅ নিশ্চিত করুন", "✅ Confirm & release"), callback_data=f"mk:conf:{o.id}")],
                             [Btn(text=L(lang, "⚠️ সমস্যা আছে", "⚠️ Problem"), callback_data=f"mk:disp:{o.id}")]])
    await _notify(bot, o.buyer_id, L(lang, "📦 <b>ডেলিভারি এসেছে</b>\n\n", "📦 <b>Your order was delivered</b>\n\n") + _order_text(o, lang, o.buyer_id), kb)
    await _send_file(bot, o.buyer_id, o)


async def _send_file(bot: Bot, chat_id: int, o: MkOrder):
    kind, _, fid = (o.delivery_ref or "").partition(":")
    try:
        if kind == "doc":
            await bot.send_document(chat_id, fid)
        elif kind == "photo":
            await bot.send_photo(chat_id, fid)
        elif kind == "video":
            await bot.send_video(chat_id, fid)
        elif kind == "audio":
            await bot.send_audio(chat_id, fid)
    except Exception:
        logger.warning("could not send delivery file")


# ---------------------------------------------------------------------------------------------------------- payments
@router.pre_checkout_query(F.invoice_payload.startswith("mkt:"))
async def pre_checkout(q: PreCheckoutQuery, session):
    try:
        _, kind, ref = q.invoice_payload.split(":", 2)
        if q.currency != "XTR":
            raise svc.MarketError("bad_payment", "Unsupported currency.")
        if kind == "o":
            await svc.check_order_payable(session, ref, q.from_user.id, q.total_amount)
        elif kind == "s":
            await svc.check_sub_payable(session, ref, q.from_user.id, q.total_amount)
        else:
            raise svc.MarketError("bad_payment", "Unknown invoice.")
        await q.answer(ok=True)
    except svc.MarketError as e:
        await q.answer(ok=False, error_message=e.en[:200])
    except Exception:
        logger.exception("pre_checkout")
        await q.answer(ok=False, error_message="Payment cannot be processed right now.")


@router.message(F.successful_payment.invoice_payload.startswith("mkt:"))
async def paid(message: Message, session, bot: Bot):
    p = message.successful_payment
    uid = message.from_user.id
    try:
        _, kind, ref = p.invoice_payload.split(":", 2)
        lang = await _lang(session, uid)
        if kind == "s":
            sub, new = await svc.activate_sub(session, ref, uid, p.telegram_payment_charge_id, p.total_amount)
            await session.commit()
            if new:
                await message.answer(L(lang, f"✅ প্রিমিয়াম সেলার সক্রিয়! মেয়াদ: <b>{svc.aware(sub.expires_at):%Y-%m-%d}</b>। এখন পণ্য যোগ করুন।", f"✅ Premium Seller is active until <b>{svc.aware(sub.expires_at):%Y-%m-%d}</b>. You can list products now."),
                                     parse_mode=ParseMode.HTML, reply_markup=Kb(inline_keyboard=[[Btn(text=L(lang, "🏪 আমার পণ্য", "🏪 My Products"), callback_data="mk:mine:0")]]))
        elif kind == "o":
            o, new = await svc.mark_paid(session, ref, uid, p.telegram_payment_charge_id, p.total_amount)
            await session.commit()
            if new:
                await message.answer(L(lang, f"✅ পেমেন্ট এসক্রোতে জমা হয়েছে। সেলার শীঘ্রই ডেলিভারি দেবেন।\n#{o.id[:8]}", f"✅ Payment received and held in escrow. The seller will deliver soon.\n#{o.id[:8]}"),
                                     reply_markup=Kb(inline_keyboard=[[Btn(text=L(lang, "📦 অর্ডার", "📦 Order"), callback_data=f"mk:od:{o.id}")]]))
                sl = await _lang(session, o.seller_id)
                await _notify(bot, o.seller_id, L(sl, f"🛒 <b>নতুন অর্ডার</b>: {esc(o.title_snap)} · {o.gross_stars:,}⭐\nঅনুগ্রহ করে ডেলিভারি দিন।", f"🛒 <b>New order</b>: {esc(o.title_snap)} · {o.gross_stars:,}⭐\nPlease deliver it."),
                              Kb(inline_keyboard=[[Btn(text=L(sl, "📦 ডেলিভারি দিন", "📦 Deliver"), callback_data=f"mk:dlv:{o.id}")]]))
        else:
            raise svc.MarketError("bad_payment", "unknown payload")
    except Exception as e:
        logger.exception("marketplace payment processing failed")
        await session.rollback()
        for aid in ADMIN_IDS:                                     # money arrived but we could not record it: never lose it silently
            await _notify(bot, aid, f"🚨 <b>Marketplace payment needs attention</b>\nuser <code>{uid}</code> · {p.total_amount} Stars\npayload <code>{esc(p.invoice_payload)}</code>\ncharge <code>{esc(p.telegram_payment_charge_id)}</code>\nerror: {esc(type(e).__name__)}")
        await message.answer("⚠️ We received your payment but could not finish processing it. Support has been notified; you will not be charged twice. Use /paysupport if needed.")


# ---------------------------------------------------------------------------------------------------------- seller products
async def mine_screen(target, session, uid: int, page: int):
    lang = await _lang(session, uid)
    items = (await session.execute(select(MkProduct).where(MkProduct.seller_id == uid, MkProduct.status != "removed").order_by(MkProduct.created_at.desc()).limit(PAGE + 1).offset(page * PAGE))).scalars().all()
    rows = [[Btn(text=f"{'🟢' if p.status == 'active' else '⏸'} {p.title[:30]} · {p.price_stars:,}⭐", callback_data=f"mk:mp:{p.id}")] for p in items[:PAGE]]
    nav = ([Btn(text="◀️", callback_data=f"mk:mine:{page - 1}")] if page else []) + ([Btn(text="▶️", callback_data=f"mk:mine:{page + 1}")] if len(items) > PAGE else [])
    if nav:
        rows.append(nav)
    if await svc.is_premium(session, uid):
        rows.append([Btn(text=L(lang, "➕ নতুন পণ্য যোগ করুন", "➕ Add a product"), callback_data="mk:add")])
    a = _app_btn(lang, label=L(lang, "🚀 মিনি অ্যাপে ম্যানেজ", "🚀 Manage in Mini App"))
    if a:
        rows.append([a])
    rows.append([Btn(text=L(lang, "⭐ প্রিমিয়াম", "⭐ Premium"), callback_data="mk:prem"), Btn(text="⬅️", callback_data="mk:home")])
    prem = await svc.is_premium(session, uid)
    note = "" if prem else L(lang, "\n\n⚠️ প্রিমিয়াম সেলার সক্রিয় নয়: আপনার পণ্য লুকানো আছে।", "\n\n⚠️ Premium Seller is not active: your listings are hidden.")
    await _send_or_edit(target, L(lang, "🏪 <b>আমার পণ্য</b>", "🏪 <b>My products</b>") + ("" if items else L(lang, "\nএখনো কোনো পণ্য নেই।", "\nNo products yet.")) + note, Kb(inline_keyboard=rows))


# ---------------------------------------------------------------------------------------------------------- add a product in the chat
def _skip(text: str) -> bool:
    return (text or "").strip().lower() in ("-", "skip", "না", "স্কিপ")


async def start_add_product(target_msg: Message, session, state: FSMContext, uid: int):
    lang = await _lang(session, uid)
    if not await svc.is_premium(session, uid):
        return await target_msg.answer(L(lang, "⚠️ পণ্য যোগ করতে সক্রিয় প্রিমিয়াম সেলার লাগবে।", "⚠️ You need an active Premium Seller subscription to add products."),
                                       reply_markup=Kb(inline_keyboard=[[Btn(text=L(lang, "⭐ প্রিমিয়াম সেলার", "⭐ Premium Seller"), callback_data="mk:prem")]]))
    await state.clear()
    await state.set_state(AddProduct.title)
    await state.update_data(p={})
    await target_msg.answer(L(lang, "➕ <b>নতুন পণ্য</b>\n১/৬ · পণ্যের শিরোনাম লিখুন (৩–১২০ অক্ষর)।\nবাতিল: /market", "➕ <b>New product</b>\nStep 1/6 · Send the product title (3-120 characters).\nCancel: /market"), parse_mode=ParseMode.HTML)


@router.message(Command("addproduct"))
async def cmd_addproduct(message: Message, session, state: FSMContext):
    await start_add_product(message, session, state, message.from_user.id)


@router.message(StateFilter(AddProduct.title, AddProduct.desc, AddProduct.price, AddProduct.notes, AddProduct.ref))
async def add_product_step(message: Message, session, state: FSMContext):
    text = (message.text or "").strip()
    if text.startswith("/"):
        await state.clear()
        raise SkipHandler
    uid = message.from_user.id
    lang = await _lang(session, uid)
    cur = await state.get_state()
    p = (await state.get_data()).get("p", {})

    async def ask(next_state, bn: str, en: str):
        await state.set_state(next_state)
        await state.update_data(p=p)
        await message.answer(L(lang, bn, en), parse_mode=ParseMode.HTML)

    if cur == AddProduct.title.state:
        if not 3 <= len(text) <= 120:
            return await message.answer(L(lang, "❌ শিরোনাম ৩–১২০ অক্ষরের হতে হবে।", "❌ The title must be 3-120 characters."))
        p["title"] = " ".join(text.split())
        await ask(AddProduct.desc, "২/৬ · পণ্যের বর্ণনা লিখুন (১০–২০০০ অক্ষর)।", "Step 2/6 · Send the description (10-2000 characters).")
    elif cur == AddProduct.desc.state:
        if not 10 <= len(text) <= 2000:
            return await message.answer(L(lang, "❌ বর্ণনা ১০–২০০০ অক্ষরের হতে হবে।", "❌ The description must be 10-2000 characters."))
        p["description"] = text
        await state.set_state(AddProduct.cat)
        await state.update_data(p=p)
        cats = [Btn(text=c.capitalize(), callback_data=f"mk:cat:{c}") for c in svc.CATEGORIES]
        await message.answer(L(lang, "৩/৬ · ক্যাটাগরি বেছে নিন।", "Step 3/6 · Pick a category."), reply_markup=Kb(inline_keyboard=[cats[i:i + 3] for i in range(0, len(cats), 3)]))
    elif cur == AddProduct.price.state:
        c = await cfg.all_values(session)
        lo, hi = cfg.as_int(c, "min_product_stars"), cfg.as_int(c, "max_product_stars")
        if not text.isdigit() or not lo <= int(text) <= hi:
            return await message.answer(L(lang, f"❌ দাম {lo}–{hi} Stars এর মধ্যে একটি সংখ্যা হতে হবে।", f"❌ The price must be a number between {lo} and {hi} Stars."))
        p["price_stars"] = int(text)
        await ask(AddProduct.notes, "৫/৬ · ডেলিভারি নোট (গোপন, কেনার পর ক্রেতা দেখবে)। না চাইলে <code>-</code> লিখুন।", "Step 5/6 · Delivery notes (private, shown to the buyer after purchase). Send <code>-</code> to skip.")
    elif cur == AddProduct.notes.state:
        p["delivery_notes"] = "" if _skip(text) else text[:2000]
        await ask(AddProduct.ref, "৬/৬ · ডেলিভারি লিংক (গোপন, https:// দিয়ে শুরু)। না চাইলে <code>-</code> লিখুন।", "Step 6/6 · Private delivery link (starting with https://). Send <code>-</code> to skip.")
    elif cur == AddProduct.ref.state:
        p["delivery_ref"] = "" if _skip(text) else text
        try:
            prod = await svc.create_product(session, uid, p)
            await session.commit()
        except svc.MarketError as e:
            await session.rollback()
            return await message.answer("❌ " + L(lang, e.bn, e.en) + L(lang, "\nআবার লিংক পাঠান বা <code>-</code> লিখুন।", "\nSend the link again or <code>-</code> to skip."), parse_mode=ParseMode.HTML)
        await state.clear()
        await message.answer(L(lang, f"✅ পণ্য যোগ হয়েছে: <b>{esc(prod.title)}</b> · {prod.price_stars:,}⭐\nএটি এখন মার্কেটপ্লেসে দেখা যাবে।\n🖼 ক্রেতার প্রিভিউয়ের জন্য মিনি অ্যাপে ছবি, ভিডিও ও ডেমো লিংক যোগ করুন।", f"✅ Product added: <b>{esc(prod.title)}</b> · {prod.price_stars:,}⭐\nIt is now visible in the marketplace.\n🖼 Add photos, a video and demo links in the Mini App so buyers can preview it."),
                             parse_mode=ParseMode.HTML, reply_markup=Kb(inline_keyboard=[[Btn(text=L(lang, "🏪 আমার পণ্য", "🏪 My Products"), callback_data="mk:mine:0"), Btn(text=L(lang, "➕ আরেকটি", "➕ Another"), callback_data="mk:add")]]))


# ---------------------------------------------------------------------------------------------------------- admin
async def admin_screen(target, session):
    c = await cfg.all_values(session)
    open_d = await session.scalar(select(func.count(MkOrder.id)).where(MkOrder.status == "DISPUTED"))
    promo = "ON" if pricing.promo_active(c, datetime.now(timezone.utc).date()) else "off (set promo_start/promo_end or promo_month)"
    text = ("🛠 <b>Marketplace admin</b>\n\n"
            f"Monthly: <b>{c['base_monthly_stars']}</b>⭐ · yearly discount <b>{c['yearly_discount_pct']}%</b>\n"
            f"New-user <b>{c['new_user_discount_pct']}%</b> · renewal <b>{c['renewal_discount_pct']}%</b> · promo <b>{c['promo_discount_pct']}%</b> ({promo})\n"
            f"Rule: <b>{c['discount_rule']}</b> (cap {c['max_discount_pct']}%)\n"
            f"Split: seller <b>{c['seller_pct']}%</b> · affiliate <b>{c['affiliate_pct']}%</b> (window {c['affiliate_window_days']}d) · auto-release {c['auto_release_hours']}h\n\n"
            "Commands:\n<code>/mkset key value</code>\n<code>/mkgrant user_id monthly|yearly|days</code> (free Premium)\n<code>/mkrevoke user_id</code>\n<code>/mkdiscount user_id pct [days]</code>\n<code>/mkpayout user_id stars</code>\n<code>/mkbalance user_id</code>\n"
            f"Keys: {', '.join(sorted(cfg.SPEC))}")
    kb = Kb(inline_keyboard=[[Btn(text=f"⚖️ Disputes ({open_d})", callback_data="mk:ad:disp"), Btn(text="📜 Events", callback_data="mk:ad:ev")], [Btn(text="⬅️", callback_data="mk:home")]])
    await _send_or_edit(target, text, kb)


def _admin_only(uid: int) -> bool:
    return uid in ADMIN_IDS


@router.message(Command("mkadmin"))
async def cmd_mkadmin(message: Message, session):
    if _admin_only(message.from_user.id):
        await admin_screen(message, session)


@router.message(Command("mkset"))
async def cmd_mkset(message: Message, command: CommandObject, session):
    if not _admin_only(message.from_user.id):
        return
    parts = (command.args or "").split(None, 1)
    if len(parts) != 2:
        return await message.answer("Usage: /mkset key value (value 'off' clears a date). Keys: " + ", ".join(sorted(cfg.SPEC)))
    try:
        old, new = await cfg.set_value(session, parts[0], parts[1], message.from_user.id)
        await session.commit()
        await message.answer(f"✅ {parts[0]}: {old!r} → {new!r} (logged)")
    except cfg.CfgError as e:
        await session.rollback()
        await message.answer(f"❌ {e}")


@router.message(Command("mkdiscount"))
async def cmd_mkdiscount(message: Message, command: CommandObject, session):
    if not _admin_only(message.from_user.id):
        return
    from datetime import timedelta
    from market.models import MkAdminAudit, MkUserDiscount
    a = (command.args or "").split()
    if len(a) not in (2, 3) or not a[0].isdigit() or not a[1].isdigit() or not 0 <= int(a[1]) <= 90 or (len(a) == 3 and not a[2].isdigit()):
        return await message.answer("Usage: /mkdiscount user_id pct(0-90) [days]   (pct 0 removes it)")
    uid, pct = int(a[0]), int(a[1])
    if not await session.scalar(select(func.count(User.id)).where(User.id == uid)):
        return await message.answer("❌ Unknown user")
    row = await session.get(MkUserDiscount, uid)
    old = f"{row.pct}%" if row else "none"
    exp = datetime.now(timezone.utc) + timedelta(days=int(a[2])) if len(a) == 3 else None
    if pct == 0 and row:
        await session.delete(row)
    elif pct:
        if row:
            row.pct, row.expires_at, row.created_by = pct, exp, message.from_user.id
        else:
            session.add(MkUserDiscount(user_id=uid, pct=pct, expires_at=exp, created_by=message.from_user.id))
    session.add(MkAdminAudit(key=f"user_discount:{uid}", old_value=old, new_value=f"{pct}%" + (f" until {exp:%Y-%m-%d}" if exp else ""), changed_by=message.from_user.id))
    from market.events import log_event
    await log_event(session, "USER_DISCOUNT_SET", message.from_user.id, "user", str(uid), {"old": old, "pct": pct, "days": a[2] if len(a) == 3 else None})
    await session.commit()
    await message.answer(f"✅ Custom discount for {uid}: {old} → {pct}%")


@router.message(Command("mkgrant"))
async def cmd_mkgrant(message: Message, command: CommandObject, session, bot: Bot):
    """Admin: give a user Premium Seller for free (no payment)."""
    if not _admin_only(message.from_user.id):
        return
    from market.models import MkAdminAudit
    a = (command.args or "").split(None, 2)
    if len(a) < 2 or not a[0].isdigit():
        return await message.answer("Usage: /mkgrant user_id monthly|yearly|days [note]\nExample: /mkgrant 123456789 monthly gift\nUndo: /mkrevoke user_id")
    uid = int(a[0])
    if not await session.scalar(select(func.count(User.id)).where(User.id == uid)):
        return await message.answer("❌ Unknown user (they must have started the bot).")
    try:
        sub = await svc.grant_sub(session, uid, a[1], message.from_user.id, a[2] if len(a) > 2 else "")
        session.add(MkAdminAudit(key=f"sub_grant:{uid}", old_value="", new_value=f"{a[1]} until {svc.aware(sub.expires_at):%Y-%m-%d}", changed_by=message.from_user.id))
        await session.commit()
    except svc.MarketError as e:
        await session.rollback()
        return await message.answer(f"❌ {e.en}")
    await message.answer(f"✅ Premium Seller granted to {uid} until {svc.aware(sub.expires_at):%Y-%m-%d} (free, logged).")
    lang = await _lang(session, uid)
    await _notify(bot, uid, L(lang, f"🎁 আপনাকে প্রিমিয়াম সেলার দেওয়া হয়েছে, মেয়াদ <b>{svc.aware(sub.expires_at):%Y-%m-%d}</b> পর্যন্ত। এখন পণ্য যোগ করতে পারেন।", f"🎁 You were given Premium Seller until <b>{svc.aware(sub.expires_at):%Y-%m-%d}</b>. You can list products now."),
                  Kb(inline_keyboard=[[Btn(text=L(lang, "🏪 আমার পণ্য", "🏪 My Products"), callback_data="mk:mine:0")]]))


@router.message(Command("mkrevoke"))
async def cmd_mkrevoke(message: Message, command: CommandObject, session):
    if not _admin_only(message.from_user.id):
        return
    arg = (command.args or "").strip()
    if not arg.isdigit():
        return await message.answer("Usage: /mkrevoke user_id   (ends admin-gifted Premium only; paid periods are not touched)")
    n = await svc.revoke_grants(session, int(arg), message.from_user.id)
    await session.commit()
    await message.answer(f"✅ Ended {n} gifted period(s) for {arg}.")


@router.message(Command("mkbalance"))
async def cmd_mkbalance(message: Message, command: CommandObject, session):
    if _admin_only(message.from_user.id) and (command.args or "").strip().isdigit():
        uid = int(command.args.strip())
        await message.answer(f"💰 Seller balance of {uid}: {await svc.seller_balance(session, uid):,}⭐")


@router.message(Command("mkpayout"))
async def cmd_mkpayout(message: Message, command: CommandObject, session):
    if not _admin_only(message.from_user.id):
        return
    a = (command.args or "").split()
    if len(a) != 2 or not a[0].isdigit() or not a[1].isdigit():
        return await message.answer("Usage: /mkpayout user_id stars   (records a manual payout you already made)")
    try:
        left = await svc.record_payout(session, int(a[0]), int(a[1]), message.from_user.id, "manual payout")
        await session.commit()
        await message.answer(f"✅ Recorded. Remaining balance: {left:,}⭐")
    except svc.MarketError as e:
        await session.rollback()
        await message.answer(f"❌ {e.en}")


async def _resolve(query: CallbackQuery, session, bot: Bot, action: str, oid: str):
    from market.admin_ops import resolve_dispute
    act = "RELEASE_TO_SELLER" if action == "R" else "REFUND_TO_BUYER"
    try:
        o = await resolve_dispute(session, bot, oid, act, query.from_user.id)
    except Exception as e:
        await session.rollback()
        logger.exception("dispute resolution failed")
        return await query.message.answer(f"❌ Could not resolve: {esc(str(e))[:300]}\nThe order stays DISPUTED.")
    await _send_or_edit(query, f"✅ {o.status} · #{o.id[:8]} ({'RELEASE_TO_SELLER' if action == 'R' else 'REFUND_TO_BUYER'})")
    for uid_, txt in ((o.buyer_id, ("↩️ আপনার পেমেন্ট ফেরত দেওয়া হয়েছে।", "↩️ Your payment was refunded.") if action == "F" else ("⚖️ বিতর্কটি নিষ্পত্তি হয়েছে: পেমেন্ট সেলারকে দেওয়া হয়েছে।", "⚖️ Your dispute was resolved: the payment was released to the seller.")),
                      (o.seller_id, ("⚖️ বিতর্ক নিষ্পত্তি: পেমেন্ট আপনার ব্যালেন্সে।", "⚖️ Dispute resolved: the payment was credited to your balance.") if action == "R" else ("⚖️ বিতর্ক নিষ্পত্তি: ক্রেতাকে রিফান্ড করা হয়েছে।", "⚖️ Dispute resolved: the buyer was refunded."))):
        await _notify(bot, uid_, L(await _lang(session, uid_), txt[0], txt[1]) + f"\n#{o.id[:8]}")


# ---------------------------------------------------------------------------------------------------------- callbacks
@router.callback_query(F.data.startswith("mk:"))
async def callbacks(query: CallbackQuery, session, state: FSMContext, bot: Bot):
    uid = query.from_user.id
    parts = query.data.split(":")
    act = parts[1]
    lang = await _lang(session, uid)
    try:
        if act == "noop":
            return await query.answer()
        if act == "home":
            await state.clear()
            await hub(query, session, uid)
        elif act == "b":
            await browse_screen(query, session, uid, parts[2], int(parts[3]))
        elif act == "p":
            await product_screen(query, session, uid, parts[2])
        elif act == "med":
            p = await session.get(MkProduct, parts[2])
            if not p or p.status != "active" or not await svc.is_premium(session, p.seller_id):
                return await query.answer(L(lang, "পাওয়া যায়নি।", "Not available."), show_alert=True)
            ms = (await svc.media_for(session, [p.id])).get(p.id, [])
            imgs = [m for m in ms if m.kind == "image"][:3]
            vid = next((m for m in ms if m.kind == "video"), None)
            if len(imgs) == 1:
                await bot.send_photo(uid, imgs[0].tg_file_id, caption=p.title[:200])
            elif imgs:
                await bot.send_media_group(uid, [InputMediaPhoto(media=m.tg_file_id, caption=(p.title[:200] if i == 0 else None)) for i, m in enumerate(imgs)])
            if vid:
                await (bot.send_video(uid, vid.tg_file_id) if vid.tg_kind == "video" else bot.send_animation(uid, vid.tg_file_id))
        elif act == "buy":
            await send_order_invoice(bot, query.message.chat.id, session, uid, parts[2])
        elif act == "prem":
            await premium_screen(query, session, uid)
        elif act == "sub" and parts[2] in pricing.PLANS:
            await send_sub_invoice(bot, query.message.chat.id, session, uid, parts[2])
        elif act == "o":
            await orders_screen(query, session, uid, parts[2], int(parts[3]))
        elif act == "od":
            o = await session.get(MkOrder, parts[2])
            if not o or uid not in (o.buyer_id, o.seller_id) and uid not in ADMIN_IDS:
                return await query.answer("Not found", show_alert=True)
            await _send_or_edit(query, _order_text(o, lang, uid), _order_kb(o, lang, uid, uid in ADMIN_IDS))
        elif act == "file":
            o = await session.get(MkOrder, parts[2])
            if o and o.buyer_id == uid and o.status in ("DELIVERED", "COMPLETED", "DISPUTED"):
                await _send_file(bot, uid, o)
        elif act == "conf":                                              # step 1: ask, because releasing is final
            await _send_or_edit(query, L(lang, "পেমেন্ট সেলারকে ছেড়ে দেবেন? এটি ফেরানো যাবে না।", "Release the payment to the seller? This cannot be undone."),
                                Kb(inline_keyboard=[[Btn(text=L(lang, "✅ হ্যাঁ, ছাড়ুন", "✅ Yes, release"), callback_data=f"mk:confy:{parts[2]}"), Btn(text="❌", callback_data=f"mk:od:{parts[2]}")]]))
        elif act == "confy":
            o, new = await svc.confirm(session, parts[2], uid)
            await session.commit()
            await _send_or_edit(query, L(lang, "✅ পেমেন্ট সেলারকে ছাড়া হয়েছে। ধন্যবাদ!", "✅ Payment released to the seller. Thank you!"), Kb(inline_keyboard=[[Btn(text="📦", callback_data="mk:o:b:0")]]))
            if new:
                sl = await _lang(session, o.seller_id)
                await _notify(bot, o.seller_id, L(sl, f"✅ <b>অর্ডার সম্পন্ন</b>: {esc(o.title_snap)}\n+{o.seller_stars:,}⭐ আপনার ব্যালেন্সে।", f"✅ <b>Order completed</b>: {esc(o.title_snap)}\n+{o.seller_stars:,}⭐ added to your balance."))
        elif act == "dlv":
            o = await session.get(MkOrder, parts[2])
            if not o or o.seller_id != uid or o.status != "IN_ESCROW":
                return await query.answer(L(lang, "এখন ডেলিভারি দেওয়া যাবে না।", "Cannot deliver this order now."), show_alert=True)
            await state.set_state(Deliver.waiting)
            await state.update_data(order_id=o.id)
            await query.message.answer(L(lang, "📦 ডেলিভারি পাঠান: লিংক বা লেখা, অথবা ফাইল/ছবি/ভিডিও (ক্যাপশনসহ)।\nবাতিল: /market", "📦 Send the delivery now: a link or text, or a file/photo/video (with a caption).\nCancel: /market"))
        elif act == "disp":
            o = await session.get(MkOrder, parts[2])
            if not o or o.buyer_id != uid or o.status not in ("IN_ESCROW", "DELIVERED"):
                return await query.answer(L(lang, "এখন বিতর্ক খোলা যাবে না।", "Cannot open a dispute now."), show_alert=True)
            await state.set_state(Dispute.waiting)
            await state.update_data(order_id=o.id)
            await query.message.answer(L(lang, "⚠️ সমস্যাটি লিখে পাঠান (কমপক্ষে ১০ অক্ষর)।\nবাতিল: /market", "⚠️ Describe the problem in one message (at least 10 characters).\nCancel: /market"))
        elif act == "add":
            await start_add_product(query.message, session, state, uid)
        elif act == "cat":
            if await state.get_state() != AddProduct.cat.state or parts[2] not in svc.CATEGORIES:
                return await query.answer()
            p = (await state.get_data()).get("p", {})
            p["category"] = parts[2]
            await state.set_state(AddProduct.price)
            await state.update_data(p=p)
            await query.message.answer(L(lang, f"৪/৬ · দাম লিখুন (Stars, পূর্ণসংখ্যা)। ক্যাটাগরি: {parts[2]}", f"Step 4/6 · Send the price in Stars (whole number). Category: {parts[2]}"))
        elif act == "mine":
            await mine_screen(query, session, uid, int(parts[2]))
        elif act == "mp":
            p = await session.get(MkProduct, parts[2])
            if not p or p.seller_id != uid or p.status == "removed":
                return await query.answer("Not found", show_alert=True)
            tog = ("paused", L(lang, "⏸ বিরতি", "⏸ Pause")) if p.status == "active" else ("active", L(lang, "▶️ চালু", "▶️ Activate"))
            await _send_or_edit(query, f"🏷 <b>{esc(p.title)}</b>\n⭐ {p.price_stars:,} · {esc(p.category)} · {p.status}\n{L(lang, 'বিক্রি', 'sold')}: {p.sales}",
                                Kb(inline_keyboard=[[Btn(text=tog[1], callback_data=f"mk:ps:{p.id}:{tog[0]}"), Btn(text=L(lang, "🗑 সরান", "🗑 Remove"), callback_data=f"mk:ps:{p.id}:removed")]]
                                                + ([[_app_btn(lang, label=L(lang, "🖼 ছবি/ভিডিও/লিংক যোগ (মিনি অ্যাপ)", "🖼 Photos, video & links (Mini App)"))]] if _app_btn(lang) else []) + [[Btn(text="⬅️", callback_data="mk:mine:0")]]))
        elif act == "ps":
            await svc.set_product_status(session, uid, parts[2], parts[3])
            await session.commit()
            await mine_screen(query, session, uid, 0)
        elif act == "legal":
            secs = legal.sections("terms", lang) + legal.sections("privacy", lang)
            text = "📜 <b>" + L(lang, "শর্তাবলী ও গোপনীয়তা (সারাংশ)", "Terms & Privacy (summary)") + "</b>\n\n" + "\n\n".join(f"<b>{esc(t)}</b>\n{esc(b)}" for t, b in secs)
            await _send_or_edit(query, text[:3900], Kb(inline_keyboard=[[Btn(text="📄 Terms", url=_legal_url("terms")), Btn(text="🔒 Privacy", url=_legal_url("privacy"))], [Btn(text="⬅️", callback_data="mk:home")]]))
        elif act == "ad" and _admin_only(uid):
            await _admin_cb(query, session, parts)
        elif act == "rs" and _admin_only(uid):
            await _send_or_edit(query, ("Release the payment to the seller?" if parts[2] == "R" else "Refund the buyer in Stars?") + f"\n#{parts[3][:8]}",
                                Kb(inline_keyboard=[[Btn(text="✅ Confirm", callback_data=f"mk:rsy:{parts[2]}:{parts[3]}"), Btn(text="❌", callback_data="mk:ad:disp")]]))
        elif act == "rsy" and _admin_only(uid):
            await _resolve(query, session, bot, parts[2], parts[3])
        else:
            return await query.answer()
    except svc.MarketError as e:
        await session.rollback()
        await query.answer(L(lang, e.bn, e.en)[:190], show_alert=True)
        return
    await query.answer()


async def _admin_cb(query: CallbackQuery, session, parts):
    if len(parts) == 2:
        return await admin_screen(query, session)
    if parts[2] == "disp":
        rows = (await session.execute(select(MkOrder).where(MkOrder.status == "DISPUTED").order_by(MkOrder.created_at).limit(10))).scalars().all()
        text = "⚖️ <b>Open disputes</b>" + ("" if rows else "\nNone.")
        kb = [[Btn(text=f"#{o.id[:8]} · {o.title_snap[:24]} · {o.gross_stars}⭐", callback_data=f"mk:od:{o.id}")] for o in rows]
        for o in rows:
            text += f"\n\n#{o.id[:8]} buyer {o.buyer_id} / seller {o.seller_id}\n{esc(o.dispute_reason)}"
        await _send_or_edit(query, text[:3900], Kb(inline_keyboard=kb + [[Btn(text="⬅️", callback_data="mk:ad")]]))
    elif parts[2] == "ev":
        ev = (await session.execute(select(MkEvent).order_by(MkEvent.created_at.desc()).limit(15))).scalars().all()
        text = "📜 <b>Recent events</b>\n" + "\n".join(f"{e.created_at:%m-%d %H:%M} {e.kind} {e.entity}:{e.entity_id[:8]} by {e.actor_id}" for e in ev)
        await _send_or_edit(query, text[:3900], Kb(inline_keyboard=[[Btn(text="⬅️", callback_data="mk:ad")]]))


# ---------------------------------------------------------------------------------------------------------- FSM: delivery + dispute text
@router.message(Deliver.waiting)
async def got_delivery(message: Message, session, state: FSMContext, bot: Bot):
    if (message.text or "").startswith("/"):
        await state.clear()
        raise SkipHandler
    data = await state.get_data()
    uid = message.from_user.id
    ref, text = "", (message.text or message.caption or "").strip()
    if message.document:
        ref = "doc:" + message.document.file_id
    elif message.photo:
        ref = "photo:" + message.photo[-1].file_id
    elif message.video:
        ref = "video:" + message.video.file_id
    elif message.audio:
        ref = "audio:" + message.audio.file_id
    elif text.lower().startswith(("http://", "https://")) and " " not in text and "\n" not in text:
        ref, text = text, ""                                      # a bare link is the delivery reference
    lang = await _lang(session, uid)
    try:
        o = await svc.deliver(session, data["order_id"], uid, text, ref)
        await session.commit()
    except svc.MarketError as e:
        await session.rollback()
        return await message.answer("❌ " + L(lang, e.bn, e.en))
    await state.clear()
    await message.answer(L(lang, "✅ ডেলিভারি পাঠানো হয়েছে। ক্রেতা নিশ্চিত করলে পেমেন্ট পাবেন।", "✅ Delivered. You get paid when the buyer confirms (or after the review period)."))
    await send_delivery_to_buyer(bot, o, await _lang(session, o.buyer_id))


@router.message(Dispute.waiting)
async def got_dispute(message: Message, session, state: FSMContext, bot: Bot):
    if (message.text or "").startswith("/"):
        await state.clear()
        raise SkipHandler
    data = await state.get_data()
    uid = message.from_user.id
    lang = await _lang(session, uid)
    try:
        o = await svc.raise_dispute(session, data["order_id"], uid, message.text or message.caption or "")
        await session.commit()
    except svc.MarketError as e:
        await session.rollback()
        return await message.answer("❌ " + L(lang, e.bn, e.en))
    await state.clear()
    await message.answer(L(lang, "⚠️ বিতর্ক খোলা হয়েছে। অ্যাডমিন পর্যালোচনা করবেন; ততক্ষণ পেমেন্ট এসক্রোতে থাকবে।", "⚠️ Dispute opened. An admin will review it; the payment stays in escrow meanwhile."))
    sl = await _lang(session, o.seller_id)
    await _notify(bot, o.seller_id, L(sl, f"⚠️ আপনার অর্ডার #{o.id[:8]}-এ বিতর্ক খোলা হয়েছে।", f"⚠️ A dispute was opened on your order #{o.id[:8]}."))
    for aid in ADMIN_IDS:
        await _notify(bot, aid, f"⚖️ <b>New dispute</b> #{o.id[:8]} · {esc(o.title_snap)} · {o.gross_stars}⭐\nbuyer <code>{o.buyer_id}</code> / seller <code>{o.seller_id}</code>\n{esc(o.dispute_reason)}",
                      Kb(inline_keyboard=[[Btn(text="💸 Release to seller", callback_data=f"mk:rs:R:{o.id}"), Btn(text="↩️ Refund buyer", callback_data=f"mk:rs:F:{o.id}")]]))
