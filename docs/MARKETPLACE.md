# Marketplace, Premium Seller and Stars escrow

Everything lives in the new `market/` package, the Mini App view `webapp/js/views/market.js` and the SQL file
`supabase/migrations/20261207000000_marketplace.sql`. No existing table, column, command or payment flow was changed.
The only edits to old files are additive hooks: router/worker registration (`main.py`), API router (`web.py`), one extra keyboard row
(`keyboards.py`), a card in Profile (`me.js`), and new sections in `terms.html` / `privacy.html`.

## How it plugs in without breaking anything
* The marketplace router is registered before the older routers but reacts ONLY to invoice payloads starting with `mkt:`, callbacks starting
  with `mk:`, its own commands and its two keyboard texts. GRAM top-ups (`topup_*`) still reach the old handlers untouched (tested).
* `/start` is observed (to record affiliate links) and then passed on to the normal handler.
* Tables are created automatically at start (`ensure_market_tables`), or run the SQL file in Supabase first. Same definitions.

## Pricing (admin-editable, calculated only on the server)
Defaults: monthly 500 Stars, yearly = 12 x monthly with 30% off = 4,200. Settings (bot `/mkset key value`, or Mini App > Marketplace > Admin):
`base_monthly_stars`, `yearly_discount_pct`, `new_user_discount_pct`, `renewal_discount_pct`, `promo_discount_pct` with `promo_start`/`promo_end`
(or `promo_month`), `discount_rule` (`highest` default or `stack`), `max_discount_pct`, plus per-user `/mkdiscount user_id pct [days]`.
* Default rule `highest`: among the discounts a user qualifies for (billing cycle, new-user or renewal, promo, custom) only the largest applies, and
  the applied rule is stored on the subscription and in the event log. `stack` adds them up, capped by `max_discount_pct`.
* A promo with neither dates nor month stays off, so a forgotten promo can never become a permanent discount.
* The invoice amount is fixed when the invoice is created and re-checked at Telegram's pre-checkout step. A client can never submit a price.
* Every settings change is written to `mk_admin_audit` (old value, new value, who, when).

## Subscription lifecycle
Pay in Stars (one-time purchase, 30 or 365 days). Renewing early extends from the current end date. One reminder is sent `renewal_reminder_days`
before the end. After expiry: no new listings, existing listings are hidden, orders already in escrow can still be delivered and released.

## Escrow and commission
`PENDING_PAYMENT -> IN_ESCROW -> DELIVERED -> COMPLETED`, plus `DISPUTED`, `REFUNDED`, `CANCELLED`. Each transition locks the order row, checks the allowed
transition table, writes the change and an event in one transaction, and is idempotent (double taps and payment replays do nothing twice).
* Release split (whole Stars, platform keeps the rounding remainder): with affiliate 80 / 15 / 5, without 80 / 0 / 20. Stored on the order
  (`gross_stars`, `seller_stars`, `affiliate_stars`, `platform_stars`, `referral_source`) and in `mk_ledger` (unique per order and kind).
* The buyer confirms to release. If they do nothing, the payment auto-releases after `auto_release_hours` (default 72, 0 = off) unless a dispute is open.
* Dispute (`RAISE_DISPUTE`): buyer describes the problem; admins get a message with `Release to seller` / `Refund buyer` buttons (also in the Mini App).
  A refund calls Telegram's `refundStarPayment` first; only if it succeeds is the order marked `REFUNDED`. On failure the order stays `DISPUTED`.
* Unpaid orders are cancelled after 24 hours.

## Things you must know (Telegram limits and assumptions)
1. **Seller payouts are manual.** Telegram does not let a bot send Stars to users (bots can only refund). Released seller Stars are kept in the ledger as a
   balance (`/mkbalance`, shown to the seller). After you pay a seller yourself (for example from your Stars/TON withdrawal), record it with `/mkpayout user_id stars`.
2. **Affiliate attribution is my assumption.** The bot records the affiliate from the `/start` parameter (`aff_<id>` by default, prefix configurable with
   `affiliate_param_prefix`) and applies the window `affiliate_window_days`. I could not verify how Telegram's own affiliate program reports a referral to a bot,
   so please check the program's documentation and, if it uses a different parameter, change the prefix. The 15% is RECORDED for accounting; the actual payout
   to affiliates is done by Telegram's program, not by this ledger.
3. Telegram Stars invoices for digital goods are the allowed payment method; the bot never handles card data.
4. The Terms/Privacy text is a template written from your spec. Have it reviewed for your country before launch.
5. Delivery files sent in the bot are stored as Telegram `file_id`s; the Mini App delivers text and links (a file upload needs the bot chat).
6. **Product previews:** each product can have up to 3 images (JPG/PNG/WebP, 5 MB each), 1 video (MP4/MOV, 20 MB) and public product/demo links (https only). Premium sellers upload them in the Mini App (Sell > New product). Files are kept in Telegram (the bot sends each file once to the seller's own chat, deletes that message and keeps the `file_id`); the Mini App shows them through signed 6-hour links so the bot token is never exposed; in the bot, buyers tap `Preview` on the product card. Uploads are checked by file content, rate-limited, and unattached uploads are purged after 24 h. The 20 MB video limit comes from Telegram's Bot API download limit.

## Commands
Users: `/market`, `/premium`, `/myorders`, `/addproduct` (add a product step by step in the chat), keyboard buttons `🛍 Marketplace` and `⭐ Premium Seller`, `/terms`, `/privacy` (existing commands, now with marketplace sections).
Admin: `/mkgrant user_id monthly|yearly|days [note]` (free Premium, no payment, logged), `/mkrevoke user_id`, `/mkadmin`, `/mkset key value`, `/mkdiscount user_id pct [days]`, `/mkbalance user_id`, `/mkpayout user_id stars`.

## Mini App
Profile > Marketplace: Shop, Orders, Sell (Premium plans, product form, my products), Terms, and Admin (pricing, disputes, event log) for admin IDs.
