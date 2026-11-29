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
HOST = os.getenv("DRISHTI_HOST", "127.0.0.1")
PORT = int(os.getenv("DRISHTI_PORT", "8000"))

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
CHIME_TTL = 60.0
SIREN_TTL = 30.0
SIREN_COOLDOWN = 30.0
SCAN_TTL = 120.0
ASK_MEMORY = 120.0      # how long a "which payment?" question stays open
MAX_PAISE = 10_000_000_00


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
