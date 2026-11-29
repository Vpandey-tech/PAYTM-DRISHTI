"""SQLite storage, the signing key and the hash-chained audit log."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from nacl.signing import SigningKey

SCHEMA = """
CREATE TABLE IF NOT EXISTS device (
  id TEXT PRIMARY KEY, merchant_id TEXT NOT NULL, merchant_name TEXT NOT NULL, bound_vpa TEXT NOT NULL,
  box_id TEXT, box_seen REAL NOT NULL DEFAULT 0, reset_wanted INTEGER NOT NULL DEFAULT 0,
  reset_done INTEGER NOT NULL DEFAULT 0, lang TEXT NOT NULL DEFAULT 'hi', sim_mode TEXT NOT NULL DEFAULT 'ok',
  stale_since INTEGER NOT NULL DEFAULT 0, attack TEXT);
CREATE TABLE IF NOT EXISTS payments (
  rrn TEXT PRIMARY KEY, merchant_id TEXT NOT NULL, amount_paise INTEGER NOT NULL, payer_vpa TEXT NOT NULL,
  payee_vpa TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('SETTLED','DEEMED_APPROVED','FAILED')),
  bank_status TEXT NOT NULL, created_ts REAL NOT NULL, settled_ts REAL);
CREATE TABLE IF NOT EXISTS commands (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('CHIME','SIREN')), rrn TEXT, scan_id TEXT,
  jti TEXT UNIQUE NOT NULL, payload TEXT NOT NULL, sig TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('QUEUED','SENT','ACKED','EXPIRED','REJECTED')),
  created_ts REAL NOT NULL, exp_ts REAL NOT NULL, acked_ts REAL);
CREATE UNIQUE INDEX IF NOT EXISTS one_live_chime ON commands(rrn)
  WHERE kind='CHIME' AND status IN ('QUEUED','SENT','ACKED');
CREATE TABLE IF NOT EXISTS cases (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, ref TEXT, state TEXT NOT NULL, verdict TEXT NOT NULL,
  code TEXT NOT NULL, data TEXT NOT NULL, command_id TEXT, deadline REAL, visible INTEGER NOT NULL,
  created_ts REAL NOT NULL, updated_ts REAL NOT NULL, rev INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS one_case_per_ref ON cases(kind, ref) WHERE kind <> 'ask';
CREATE TABLE IF NOT EXISTS steps (
  id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, ts REAL NOT NULL, code TEXT NOT NULL,
  data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tickets (
  id TEXT PRIMARY KEY, type TEXT NOT NULL CHECK (type IN ('FRAUD','TECHNICIAN','BANK')),
  ref TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('OPEN','DONE')),
  data TEXT NOT NULL, created_ts REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_ticket ON tickets(type, ref) WHERE status='OPEN';
CREATE TABLE IF NOT EXISTS scans (
  id TEXT PRIMARY KEY, vpa TEXT NOT NULL, name TEXT, created_ts REAL NOT NULL, confirmed_ts REAL);
CREATE TABLE IF NOT EXISTS audit (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, event TEXT NOT NULL, data TEXT NOT NULL,
  prev TEXT NOT NULL, hash TEXT NOT NULL);
"""

TABLES = ("device", "payments", "commands", "cases", "steps", "tickets", "scans", "audit")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    old = conn.execute("SELECT sql FROM sqlite_master WHERE name='payments'").fetchone()
    if old and "RISK_HOLD" in old["sql"]:  # created by a version that had a risk hold
        conn.executescript("".join(f"DROP TABLE IF EXISTS {t};" for t in TABLES))
    conn.executescript(SCHEMA)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(device)")}
    for name, definition in (("lang", "TEXT NOT NULL DEFAULT 'hi'"), ("sim_mode", "TEXT NOT NULL DEFAULT 'ok'"),
                             ("stale_since", "INTEGER NOT NULL DEFAULT 0"), ("attack", "TEXT")):
        if name not in columns:  # a database created by an earlier version
            conn.execute(f"ALTER TABLE device ADD COLUMN {name} {definition}")
    return conn


@contextmanager
def tx(conn: sqlite3.Connection) -> Iterator[None]:
    """One write transaction. Nested use joins the outer transaction."""
    if conn.in_transaction:
        yield
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def load_signing_key(path: Path | None) -> SigningKey:
    """The private key lives only on the server; the box receives just the public half."""
    if path is None:
        return SigningKey.generate()
    if path.exists():
        return SigningKey(bytes.fromhex(path.read_text().strip()))
    path.parent.mkdir(parents=True, exist_ok=True)
    key = SigningKey.generate()
    path.write_text(bytes(key).hex())
    return key


def _digest(prev: str, ts: float, event: str, data: str) -> str:
    return hashlib.sha256(f"{prev}|{ts!r}|{event}|{data}".encode()).hexdigest()


def audit(conn: sqlite3.Connection, now: float, event: str, /, **data: Any) -> None:
    with tx(conn):
        row = conn.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        prev = row["hash"] if row else "GENESIS"
        blob = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        ts = float(now)
        conn.execute("INSERT INTO audit (ts,event,data,prev,hash) VALUES (?,?,?,?,?)",
                     (ts, event, blob, prev, _digest(prev, ts, event, blob)))


def audit_ok(conn: sqlite3.Connection) -> bool:
    prev = "GENESIS"
    for row in conn.execute("SELECT * FROM audit ORDER BY seq"):
        if row["prev"] != prev or row["hash"] != _digest(prev, row["ts"], row["event"], row["data"]):
            return False
        prev = row["hash"]
    return True
