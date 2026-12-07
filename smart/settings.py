import os

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()            # free key from https://aistudio.google.com/apikey
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()          # optional: empty = automatic (tries current free models in turn)
SMART_ENABLED = os.getenv("SMART_NOTIFY", "1") == "1"
SEND_HOUR_UTC = int(os.getenv("SMART_SEND_HOUR_UTC", "12"))          # one digest run per day at this UTC hour
SEND_PER_SECOND = float(os.getenv("SMART_SEND_PER_SECOND", "15"))    # well under Telegram's ~30 msg/s broadcast limit
DORMANT_DAYS = int(os.getenv("SMART_DORMANT_DAYS", "7"))
MAX_USERS_PER_RUN = int(os.getenv("SMART_MAX_PER_RUN", "50000"))
