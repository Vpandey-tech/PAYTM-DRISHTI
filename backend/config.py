"""Runtime configuration. API keys stay on the server and are read from the environment."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

DATA_DIR = Path(os.getenv("DRISHTI_DATA_DIR", str(ROOT / "local_data")))

# Hosted (Render or any cloud): one public HTTPS address, every visitor needs a key.
HOSTED = os.getenv("DRISHTI_HOSTED") == "1" or bool(os.getenv("RENDER"))
HOST = os.getenv("DRISHTI_HOST", "0.0.0.0" if HOSTED else "127.0.0.1")
PORT = int(os.getenv("PORT") or os.getenv("DRISHTI_PORT") or "8000") if HOSTED else int(os.getenv("DRISHTI_PORT", "8000"))
PUBLIC_URL = (os.getenv("DRISHTI_PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")
ACCESS_KEY = os.getenv("DRISHTI_ACCESS_KEY", "").strip()   # the laptop dashboard (demo and team controls)
PHONE_KEY = os.getenv("DRISHTI_PHONE_KEY", "").strip()     # the shopkeeper's phone

MERCHANT_ID = "M_RAMESH_01"
MERCHANT_NAME = "Ramesh Kirana & General Store"
DEVICE_ID = "SB_MUM_1042"
BOUND_VPA = "ramesh@paytm"

# Seconds
FRESH_WINDOW = 15 * 60  # a payment older than this is never announced
ACK_TIMEOUT = 4.0       # silence after this long makes Drishti act
REPAIR_TIMEOUT = 6.0    # time for the box to come back after a remote reset
BOX_ALIVE = 3.0         # heartbeat younger than this means reachable
BANK_TIMEOUT = float(os.getenv("DRISHTI_BANK_TIMEOUT", "90"))  # compressed for the demo
BANK_DAY = float(os.getenv("DRISHTI_BANK_DAY", "60"))           # one daily status check; 86400 in production
BANK_BATCH = 3                                                  # this many late at once: one bank report for all
BANK_REPORT_DAYS = 3                                            # still pending after this many checks: tell the shop to go to its bank
OFFLINE_GRACE = float(os.getenv("DRISHTI_OFFLINE_GRACE", "30"))  # box off this long: call a technician; 30 min in production
CHIME_TTL = 60.0
SIREN_TTL = 30.0
SIREN_COOLDOWN = 30.0
SCAN_TTL = 120.0
ASK_MEMORY = 120.0      # how long a "which payment?" question stays open
MAX_PAISE = 10_000_000_00

# Care agent: repeated problems become a complaint, only with the shopkeeper's yes.
CARE_WINDOW = 7 * 86400          # look back one week
CARE_SOUNDBOX_REPEATS = 3        # silent-box incidents in the window before asking
CARE_BANK_REPEATS = 2            # stuck or failed bank payments
CARE_QR_REPEATS = 2              # money that never reached the shop: missing claims, wrong-account receipts, fake QR scans
CARE_QUIET = 8.0                 # ask only after this long with no customer being served
CARE_ASK_TTL = 600.0             # an unanswered question is dropped (nothing is sent)
CARE_SNOOZE = 86400.0            # "later" means not again for a day, and only with new evidence
CARE_VERIFY = float(os.getenv("DRISHTI_CARE_VERIFY", "120"))  # watch after Paytm's fix; 7 days in production


def sarvam_key() -> str:
    value = os.getenv("SARVAM_API_KEY", "").strip()
    return "" if value.startswith("MY_") else value


def gemini_key() -> str:
    value = os.getenv("GEMINI_API_KEY", "").strip()
    return "" if value.startswith("MY_") else value


def gemini_models() -> list[str]:
    """Fast models first (about 2s on a receipt), then any model named in .env. The next is tried if one fails."""
    extra = os.getenv("GEMINI_OCR_MODEL", "").strip()
    return list(dict.fromkeys(m for m in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash", extra) if m))
