# Connected social accounts: setup & policy notes

Profile → **Connected accounts** lets a user link YouTube, a Facebook Page and an Instagram professional account with the platform's own
OAuth screen and see their **own** audience growth (followers, 28-day views/reach, top content, simple insights). Read-only, nothing is
ever posted, followed or bought.

## Environment variables (Render)
| Name | Purpose |
|---|---|
| `ENCRYPTION_KEY` | **Required** (16+ random chars). Tokens are stored only when it is set; otherwise the feature stays off. Changing it later makes old tokens unreadable (users must reconnect). |
| `PUBLIC_URL` | Public https URL of this backend (the OAuth callback lives here). Already used by the ad system. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Turns on YouTube. |
| `META_APP_ID`, `META_APP_SECRET` | Turns on Facebook Pages + Instagram. |
| `META_GRAPH_VERSION` | Optional, default `v23.0`. |
| `SOCIAL_ENABLED=0` | Kill switch. |
| `SOCIAL_MAX_ACCOUNTS` | Accounts per user, default 10. |

The new tables (`social_accounts`, `social_snapshots`) are created automatically at start-up.

## Google (YouTube)
1. Google Cloud Console → new project → enable **YouTube Data API v3** and **YouTube Analytics API**.
2. OAuth consent screen: External, add your privacy policy URL (`<PUBLIC_URL>/privacy`) and the scopes
   `youtube.readonly` and `yt-analytics.readonly` (both *sensitive*: submit the app for Google verification before opening it to the public;
   until then only listed test users can connect).
3. Credentials → OAuth client ID (Web) → authorised redirect URI: `<PUBLIC_URL>/api/social/callback/youtube`.

## Meta (Facebook Pages + Instagram)
1. developers.facebook.com → create an app (Business type) → add **Facebook Login**.
2. Valid OAuth redirect URI: `<PUBLIC_URL>/api/social/callback/meta`.
3. Settings → Basic: Privacy Policy URL `<PUBLIC_URL>/privacy`; **Data deletion callback URL** `<PUBLIC_URL>/api/social/meta/data-deletion`;
   Deauthorize callback `<PUBLIC_URL>/api/social/meta/deauthorize`.
4. Permissions to request through App Review: `pages_show_list`, `pages_read_engagement`, `read_insights`, `instagram_basic`,
   `instagram_manage_insights`. Until approved, only app admins/testers can connect.
5. The Instagram account must be a Professional account linked to a Facebook Page.

## Link mode (no login, works today)
Users paste a public channel / page link (or a YouTube `@handle`) in **Profile → Connected accounts → Add by link**. Nothing needs
Google or Meta approval.

* `SOCIAL_LINKS_ENABLED` (default on) switches the feature. It does not need `ENCRYPTION_KEY`.
* `YOUTUBE_API_KEY` (free): Google Cloud → APIs & Services → Credentials → **Create credentials → API key**, with *YouTube Data API v3*
  enabled. With it the bot reads PUBLIC subscriber / view / video counts once a day and shows "followers gained since added".
  Without it YouTube links are still accepted and tracked, just without follower numbers.
* Facebook, Instagram, TikTok, Telegram and X links are stored and click-tracked. Their public follower numbers are not available
  through official APIs without the owner's permission, so the app does not pretend to read them.
* `SOCIAL_MAX_LINKS` (default 20) limits links per user.
* **Tracked link:** every added link gets `<PUBLIC_URL>/go/<code>`. Each visit is counted (total + unique per visitor per day) and the
  visitor is redirected to the real page. Add `?s=ads` (any short label) to see which source sent the clicks. Redirects only go to
  allow-listed hosts (YouTube, Facebook, Instagram, TikTok, Telegram, X), so the tracker cannot be abused as an open redirect.
* Link previews and crawlers are redirected but not counted.
* Everything above stays unchanged when you later finish Google / Meta verification: OAuth accounts and links live side by side.

## Ads for channels and pages (works with link mode)
Advertisers can now promote a YouTube channel / video, a Facebook page, an Instagram profile, TikTok or X page through the existing
ad marketplace (ads are posted in publishers' Telegram channels, billed per 1,000 views or per click).

* `AD_ALLOW_SOCIAL_LINKS` (default `1`): ad buttons may point to youtube/facebook/instagram/tiktok/x/t.me and to the bot's own
  `/go/<code>` tracked links. Any other host is still refused (`AD_ALLOW_EXTERNAL_LINKS` stays `0`). Admin review still applies.
* **Ready-made buttons:** in *New campaign* the form lists the advertiser's added links with one-tap buttons (🔔 Subscribe,
  ▶️ Watch, 👍 Follow, 🔗 Open). Subscribe uses YouTube's official `sub_confirmation=1` prompt.
* **Two buttons per ad** (e.g. Subscribe + Watch videos). Clicks on either are counted and billed as ad clicks.
* **Attribution:** preset buttons go through `/go/<code>?s=ad`, so the link's analytics show clicks from the ad (source "ad") next to
  subscriber growth since the link was added.
* Ads never reward viewers for subscribing or following. Do not add such rewards (YouTube/Meta/Telegram fake-engagement rules).
* Existing databases get the two new columns (`button2_text`, `button2_url`) automatically on start (`migrate_ads_buttons`).

## Smart layer: Gemini notifications, fraud filter, ROI, A/B tests, link-in-bio
All free. New environment variables (all optional):

* `GEMINI_API_KEY` (free: https://aistudio.google.com/apikey) (the key is all you need; `GEMINI_MODEL` is optional, and when it is empty or a model name is retired the bot tries the current free models in turn).
  Gemini only writes the WORDING of messages, once per (message type, language) per day and cached, so the free quota is plenty. No user data is
  sent to it: numbers are filled in locally via placeholders. If the key is missing or Gemini fails, built-in English and Bengali texts are used.
* `SMART_NOTIFY` (default `1`), `SMART_SEND_HOUR_UTC` (default `12`), `SMART_SEND_PER_SECOND` (default `15`), `SMART_DORMANT_DAYS` (default `7`).
* **Daily digest** (one run a day): each user gets at most ONE message, and only when there is a real reason: ad budget under 20%, weekly growth
  report / stalled growth for a YouTube link with public numbers, welcome tips for the first 3 days, unclaimed balance for users away 7+ days, or a streak
  about to end. It never goes to users who blocked the bot, have notifications off, or tapped "Stop tips" (`users.smart_tips`). No fake activity or numbers.
* **Admin commands:** `/push <new|old|active|all|user_id> | <what to say>` shows an audience count and a preview, then sends after you confirm.
  Gemini writes it per language; max one admin push per user per 12 hours. `/digest` runs the daily digest immediately.
* **Click-fraud filter:** ad clicks from bots/script user agents, one visitor clicking too many placements, and sudden bursts are redirected but not
  counted or billed. The advertiser sees the removed total in the campaign screen.
* **ROI:** cost per click, and for ads pointing at the advertiser's own tracked link: clicks via the ad link, followers gained since the campaign start
  and an ESTIMATED cost per new follower (includes organic growth, labelled as an estimate).
* **A/B tests:** an optional second wording (and button label) per campaign. Both get a fair trial, then Thompson sampling moves most posts to the winner.
* **Link-in-bio:** `/b/<slug>`, opt-in per user, lists the added links as buttons (tracked with source "bio").
* New columns/tables are created automatically on start.

## What the API cannot do (and the app does not pretend to)
* Watch history, "who watched which video" and who follows whom are **not** available from YouTube/Facebook/Instagram APIs. The app
  shows the owner's own aggregated numbers only.
* Facebook/Instagram numbers are only history from the day of connecting (YouTube gives 28 days immediately).

## Policy checklist (Telegram Bot Developer ToS, Google, Meta)
* No scraping; only OAuth + official APIs; read-only scopes (ToS 4.3).
* Tokens encrypted at rest (ToS 4.4), never sent to the Mini App, never logged.
* Disconnect deletes everything and revokes the Google grant (ToS 4.2); Meta deletion callback implemented.
* Privacy policy updated (section 6A) incl. the Google *Limited Use* statement.
* Nothing in this feature rewards or sells followers/subscribers/views. Do not extend it into "sub4sub" style tasks for YouTube,
  Facebook or Instagram: those are fake-engagement violations on every one of these platforms, and Telegram ToS 5.2(d)(ii) lists
  "social growth manipulation" as prohibited.
