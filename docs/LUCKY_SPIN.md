# Lucky Spin Wheel (admin-controlled)

Replaces the old one-button spin with a full wheel system. The old `/api/growth/spin` endpoint still exists and is untouched; the Perks screen
opens the new wheel as soon as a published wheel exists (the new system creates one from the old prize list on the first start).

## Files
New: `spin/` (`models.py`, `engine.py`, `service.py`, `settings.py`, `notify.py`, `stats.py`, `api.py`, `handlers.py`, `worker.py`),
`webapp/js/spinmath.js`, `webapp/js/views/spin.js`, `webapp/js/views/spin_admin.js`, `supabase/migrations/20261213000000_lucky_spin.sql`.
Changed (additive only): `main.py` (tables, seed, router, worker), `web.py` (API router), `keyboards.py` (menu button `🎡 Lucky Spin Wheel`),
`api_growth.py` (`wheel_ready` flag), `webapp/js/{api,app}.js`, `views/growth.js` (opens the new wheel), `views/me.js` (Profile card).

## Database migration
Nothing to do: the bot creates the 8 `spin_*` tables at start-up and, once, turns the old prize list into a published wheel.
To review or manage it through Supabase instead, run `supabase/migrations/20261213000000_lucky_spin.sql` in the SQL editor (idempotent, RLS enabled
with no policies: the Mini App cannot touch these tables directly; every sensitive step runs in the bot backend inside a database transaction).
Environment variables: **none new**. Admins are the IDs already in `ADMIN_IDS`.

## Use of the existing systems
* **Coins** = the existing GRAM `users.balance` and `transactions` (same pattern as the old spin). Coin prizes are in-app credit, not counted as earned, never withdrawable.
* **Premium Membership** = a VIP pass (`user_passes`, kind `vip`), extended if the user already has one.
* **Free Promotion** = a Boost pass (kind `boost`). **Seller Membership** = the marketplace Premium Seller subscription (extends an existing period; logged there as admin-less grant).
* **Special Gift / Custom Reward** = delivered by a person: Approve, then "Mark as delivered".
* Streak **free-spin tickets** (kind `spin_free`) work on wheels that allow them.

## Admin: build a wheel
Profile > Lucky Spin > Admin > Wheels > Create new wheel. Set name, description, spin cost (empty = global), daily limit, minimum level, start/end,
what happens to an unavailable prize's chance, then add prizes (any number up to 40): name, icon, colour, type, value / duration, probability %,
available quantity, max winners, max wins per user, delivery mode, claim expiry, status. A live indicator shows the probability total.
**Preview** draws the wheel; **Simulate odds** runs up to 100,000 virtual spins on the saved wheel (nothing charged). **Save & publish** is refused unless
the active probabilities total exactly 100% (3-decimal precision) and there are at least 2 segments. Editing a published wheel is validated the same way.
Wheels with history are archived instead of deleted.

## Probability rules
Chosen only on the server with `secrets.randbelow`; the animation only shows the result. Prizes with no stock left, a reached winner cap, a reached
per-user cap, status disabled or 0% leave the draw. Their chance is shared out as configured per wheel: *proportional* among the remaining prizes, or *moved to No Reward*.
Each spin stores the exact odds used. **Winning chances are hidden from users by default** (new wheels and the seeded wheel). A wheel shows them only if its "Show winning probabilities" box is ticked; Admin > Settings > Winning chances has "Hide on all wheels" / "Show on all wheels". The server leaves the chances out of the response itself, so they cannot be read from the app. Admins always see them.

## Delivery
* **Automatic:** coins/membership/promotion are granted inside the spin transaction, claim = `delivered`. If a grant fails, the claim stays `pending` with a note and admins are alerted: the prize is never lost.
* **Manual:** claim `pending` with a unique code (`BG` + 6 characters), admins get a Telegram alert with Approve / Reject buttons (or use the Claims tab). Approve grants once (a second approve does nothing). Reject needs a reason, which is sent to the user; stock goes back.
* The delivery mode and prize details are **snapshotted on every claim**, so editing a prize never changes existing claims.
* Claims can expire (per prize "claim expiry hours"): they become `expired` and stock returns (worker, every 5 min).

## Settings (Admin > Settings)
Enable/disable all wheels, maintenance mode and message, global spin cost and daily limit, user-specific daily limits, and the six notification templates
(placeholders `{prize} {value} {claim} {user_id} {reason} {duration} {wheel} {name}`; empty = built-in English/Bengali default).

## Security
Server-side draw; atomic balance guard (`UPDATE ... WHERE balance >= cost`) plus row locks on the user and the wheel's prizes; idempotent requests
(`UNIQUE (user_id, request_id)`: a retry returns the same result without charging again; the Mini App reuses the request id after a network error);
daily limit counted in the database under the user lock; API rate limit 6 requests / 10 s per user; every admin route checks `ADMIN_IDS`; inputs validated
(colours, numbers, placeholders, no HTML); all wheel text is escaped; admin audit log (`spin_admin_logs`) and delivery log (`spin_delivery_logs`).

## How to test
1. Deploy. Open Profile > Lucky Spin: the wheel built from the old prizes is there. Spin once.
2. Admin > Wheels > Create: two prizes (a coin prize 50% automatic, "No Reward" 50%), publish, spin as a normal user: the coin prize is credited at once.
3. Add a Premium Membership prize in **Manual** mode: win it, check the admin alert, press Approve, check the user's VIP pass and message.
4. Reject another claim with a reason and check the user's message and that the stock came back.
5. Admin > Analytics and Logs show the activity.

## What was tested here
Engine (distribution over 200k draws, caps, stock, redistribution), the whole service on SQLite **and a real PostgreSQL** (35 checks), the schema built from the SQL file,
parallel spins on PostgreSQL (no overdraw, no double charge, last unit won by exactly one of 30 users), the API over HTTP (29 checks, all 17 admin routes closed to normal users),
Telegram messages with a fake bot, and both Mini App screens in a simulated browser (23 checks). Not tested: a real Telegram client / device, and real Telegram message delivery.
