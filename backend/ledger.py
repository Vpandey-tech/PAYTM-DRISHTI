"""The only place that can sign a Soundbox command. No LLM, speech or image data enters here."""
from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from nacl.signing import SigningKey

from backend import config, store


def sign(key: SigningKey, payload: dict[str, Any]) -> tuple[str, str]:
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return raw, key.sign(raw.encode("utf-8")).signature.hex()


def expire_commands(conn: sqlite3.Connection, now: float) -> None:
    conn.execute("UPDATE commands SET status='EXPIRED' WHERE status IN ('QUEUED','SENT') AND exp_ts<=?", (now,))


def _insert(conn, key: SigningKey, now: float, kind: str, ttl: float, body: dict[str, Any],
            rrn: str | None = None, scan_id: str | None = None) -> str:
    command_id, jti = store.new_id("cmd"), uuid.uuid4().hex
    payload = {"cmd": kind, "device_id": config.DEVICE_ID, "jti": jti, "iat": now, "exp": now + ttl, **body}
    raw, signature = sign(key, payload)
    conn.execute(
        "INSERT INTO commands (id,kind,rrn,scan_id,jti,payload,sig,status,created_ts,exp_ts) "
        "VALUES (?,?,?,?,?,?,?,'QUEUED',?,?)",
        (command_id, kind, rrn, scan_id, jti, raw, signature, now, now + ttl),
    )
    store.audit(conn, now, f"MINT_{kind}", command_id=command_id, rrn=rrn, scan_id=scan_id)
    return command_id


def mint_chime(conn: sqlite3.Connection, key: SigningKey, rrn: str, now: float) -> str | None:
    """Sign an announcement only for a fresh, settled, unannounced payment into this shop's account."""
    with store.tx(conn):
        expire_commands(conn, now)
        device = conn.execute("SELECT * FROM device WHERE id=?", (config.DEVICE_ID,)).fetchone()
        pay = conn.execute("SELECT * FROM payments WHERE rrn=?", (rrn,)).fetchone()
        if device is None or pay is None:
            return None
        amount, settled = pay["amount_paise"], pay["settled_ts"]
        if (
            pay["merchant_id"] != device["merchant_id"]
            or pay["status"] != "SETTLED"
            or pay["payee_vpa"].lower() != device["bound_vpa"].lower()
            or type(amount) is not int
            or not 0 < amount <= config.MAX_PAISE
            or settled is None
            or not -5 <= now - settled <= config.FRESH_WINDOW
        ):
            return None
        if conn.execute("SELECT 1 FROM commands WHERE kind='CHIME' AND rrn=? AND status IN ('QUEUED','SENT','ACKED')",
                        (rrn,)).fetchone():
            return None
        return _insert(conn, key, now, "CHIME", config.CHIME_TTL, {"rrn": rrn, "amount_paise": amount}, rrn=rrn)


def mint_siren(conn: sqlite3.Connection, key: SigningKey, scan_id: str, now: float) -> str | None:
    """Sign a siren only for an owner-confirmed standee scan that does not match this shop's account."""
    with store.tx(conn):
        device = conn.execute("SELECT * FROM device WHERE id=?", (config.DEVICE_ID,)).fetchone()
        scan = conn.execute("SELECT * FROM scans WHERE id=?", (scan_id,)).fetchone()
        if device is None or scan is None or scan["confirmed_ts"] is None:
            return None
        if scan["vpa"].lower() == device["bound_vpa"].lower():
            return None
        expire_commands(conn, now)
        if conn.execute("SELECT 1 FROM commands WHERE kind='SIREN' AND scan_id=? AND status IN ('QUEUED','SENT','ACKED')",
                        (scan_id,)).fetchone():
            return None
        return _insert(conn, key, now, "SIREN", config.SIREN_TTL, {"observed_vpa": scan["vpa"]}, scan_id=scan_id)
