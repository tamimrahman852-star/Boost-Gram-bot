import os

from config import ENCRYPTION_KEY, PUBLIC_URL


def _flag(name: str, default: str = "1") -> bool:
    return os.getenv(name, default).strip().lower() not in ("0", "false", "no", "off", "")


GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
META_APP_ID = os.getenv("META_APP_ID", "").strip()
META_APP_SECRET = os.getenv("META_APP_SECRET", "").strip()
META_GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v23.0").strip()

# Tokens are only stored when a real ENCRYPTION_KEY is configured (Telegram ToS 4.4: encrypt user data at rest).
KEY_OK = len(ENCRYPTION_KEY) >= 16 and ENCRYPTION_KEY != "insecure-fallback-change-me"
SOCIAL_ENABLED = _flag("SOCIAL_ENABLED") and KEY_OK

MAX_ACCOUNTS_PER_USER = int(os.getenv("SOCIAL_MAX_ACCOUNTS", "10"))
SYNC_INTERVAL_HOURS = 6          # how often the worker wakes up
MIN_SYNC_AGE_HOURS = 20          # an account is re-read at most about once a day
MANUAL_REFRESH_COOLDOWN = 600    # seconds between two manual refreshes of one account
STATE_TTL = 900                  # seconds an OAuth link stays valid

# "meta" is one Facebook Login that returns both Facebook Pages and the Instagram business accounts linked to them.
PROVIDERS = ("youtube", "meta")


def provider_enabled(provider: str) -> bool:
    if not SOCIAL_ENABLED:
        return False
    if provider == "youtube":
        return bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)
    if provider == "meta":
        return bool(META_APP_ID and META_APP_SECRET)
    return False


def redirect_uri(provider: str) -> str:
    return f"{PUBLIC_URL}/api/social/callback/{provider}"


# ---- Link mode: users paste a public channel / page link, no login. Needs no tokens, so it does not depend on ENCRYPTION_KEY.
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()      # free: Google Cloud -> Credentials -> API key (YouTube Data API v3)
LINKS_ENABLED = _flag("SOCIAL_LINKS_ENABLED")
MAX_LINKS_PER_USER = int(os.getenv("SOCIAL_MAX_LINKS", "20"))
# The tracker redirects, so it only ever sends visitors to these hosts (no open redirect for phishing).
LINK_HOSTS = ("youtube.com", "youtu.be", "facebook.com", "fb.com", "fb.me", "instagram.com", "tiktok.com", "t.me", "x.com", "twitter.com")
