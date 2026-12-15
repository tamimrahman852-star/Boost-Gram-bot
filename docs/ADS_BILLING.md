# Stars top-up rate and ad billing (CPC / CPV / CPM)

## Top-up rate
`BusinessRules.STAR_TO_COIN_RATE` = **1,900 GRAM per Telegram Star** (config.py). The top-up screen, the invoice check and the credit all read this one value.
Ad prices are in GRAM, so in Stars an ad now costs about 2.6x more than at the old 5,000 rate (minimum CPM bid 100,000 GRAM = about 53 Stars per 1,000 views).
Lower `AD_CPM_MIN`, `AD_CPV_MIN`, `AD_CPC_MIN` if you want cheaper entry prices.

## Fix: "value too long for type character varying(128)"
Telegram charge ids can exceed 128 characters (131 seen), so the payment was charged by Telegram but could not be recorded. Fixed:
the columns are now 512 characters (`stars_payments`, `mk_order`, `mk_subscription`), the bot widens existing columns automatically at start-up
(or run `supabase/migrations/20261213010000_widen_charge_id.sql`), and a failed top-up rolls back, frees the lock and alerts every admin with the charge id.
**Credit a payment that already failed:** `/stars_credit <user_id> <stars> <charge_id> [coins]`. It is recorded once; repeating it changes nothing.
For the failed payment in the log: `/stars_credit 5840225337 8 stx9IRTr6BH0PH0VpUyoUKBYY5FHOwWb3tB5VnCMhVg6wEKAzh3ECkQRhGMxWu6wOurZ4Ebd9P_CM0K4iG2np_e6LYmYwlxqn2rJQoAPdoUDGfguNrKGaXxXuDxqNNz1A9B 40000`
(40,000 = what that user was promised at the old rate; leave the last number out to use the current rate).

## Models
| Model | You pay | Bid range (GRAM) | Billed amount |
|---|---|---|---|
| CPM | per 1,000 views | 100,000 - 5,000,000 | views x bid / 1,000 |
| CPV | per single view | 100 - 5,000 | views x bid |
| CPC | per click | 10,000 - 1,000,000 | clicks x bid |
CPV and CPM are the same money (CPV bid x 1,000 = CPM bid). CPM and CPV need the view counter (`AD_VIEW_SYNC`); CPC works without it.
Billing is incremental: each check bills only what was delivered since the last one, rounds down in the advertiser's favour, never exceeds the campaign budget,
and splits every amount 80% channel owner / 20% platform so that the two parts always add up exactly.
Env vars: `AD_CPV_MIN`, `AD_CPV_MAX`, `AD_CPV_DEFAULT`, `AD_COMMISSION`.

## Analytics (campaign screen)
Impressions, clicks, CTR, bot starts, cost per click / per 1K views / per view / per bot start, daily chart, performance by channel, click rate by posting hour (UTC),
A/B results, invalid clicks removed, ROI for tracked links, and "Copy report (CSV)" (spreadsheet-safe). All numbers are totals: no identity of any viewer or clicker is stored or shown.
