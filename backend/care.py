"""Drishti's care agent: remembers every problem, spots repeats, and complains to Paytm for the shopkeeper.

Lifecycle of one complaint, per problem type:

    incidents pile up ─► ASKING ─(shopkeeper: send)─► FILED ─(Paytm: fixed)─► VERIFYING ─(quiet period)─► FIXED
                           │                            ▲                        │
                           └─(later / no answer)─► SNOOZED                       └─(problem returns)─► back to FILED

Rules that keep the shopkeeper from being pestered:
  * one question at a time, asked only in a quiet moment (no customer being served);
  * the same problem is never asked about again without new evidence, and never within the snooze period;
  * after filing, new incidents go into the existing complaint; the shopkeeper is not asked again;
  * silence is never consent: an unanswered question is snoozed, nothing is sent.

Everything here is plain rules over recorded facts. Nothing is sent without the shopkeeper's yes.
"""
from __future__ import annotations

import json
import random
import sqlite3
from collections import Counter
from datetime import datetime
from typing import Any

from backend import config, messages, store

# problem -> (label, threshold of incidents within the window)
PROBLEMS: dict[str, tuple[str, int]] = {
    "SOUNDBOX": ("Soundbox went silent", config.CARE_SOUNDBOX_REPEATS),
    "BANK": ("Payments stuck at the bank", config.CARE_BANK_REPEATS),
    "QR": ("Money not reaching the shop", config.CARE_QR_REPEATS),
}
ACTIVE = ("ASKING", "FILED", "VERIFYING")


def _one(conn: sqlite3.Connection, sql: str, *args: Any):
    return conn.execute(sql, args).fetchone()


def _hhmm(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d %b %H:%M")


# ---------------------------------------------------------------- recording facts
def record(conn: sqlite3.Connection, now: float, problem: str, ref: str, **data: Any) -> None:
    """Remember one problem. The same event (ref) is recorded once."""
    conn.execute("INSERT OR IGNORE INTO incidents (problem, ref, ts, data) VALUES (?,?,?,?)",
                 (problem, ref, now, json.dumps(data, ensure_ascii=False)))


def record_qr(conn: sqlite3.Connection, now: float, ref: str, **data: Any) -> None:
    """A QR found to pay someone else. If a customer complained about missing money in the last few minutes,
    this is the same event: the scan explains that complaint instead of counting as a second one."""
    for row in conn.execute("SELECT id, data FROM incidents WHERE problem='QR' AND complaint_id IS NULL AND ts>=? "
                            "ORDER BY ts DESC", (now - config.SCAN_TTL * 5,)).fetchall():
        old = json.loads(row["data"])
        if old["kind"] == "missing" and not old.get("vpa"):
            merged = {**old, "vpa": data.get("vpa"), "scan": ref}
            conn.execute("UPDATE incidents SET data=? WHERE id=?", (json.dumps(merged, ensure_ascii=False), row["id"]))
            return
    record(conn, now, "QR", ref, **data)


def qr_confirmed(conn: sqlite3.Connection, scan_id: str) -> None:
    for row in conn.execute("SELECT id, ref, data FROM incidents WHERE problem='QR'").fetchall():
        data = json.loads(row["data"])
        if row["ref"] == scan_id or data.get("scan") == scan_id:
            data["outcome"] = "shopkeeper confirmed it is fake; alarm sounded"
            conn.execute("UPDATE incidents SET data=? WHERE id=?", (json.dumps(data, ensure_ascii=False), row["id"]))


def outcome(conn: sqlite3.Connection, problem: str, ref: str, text: str) -> None:
    row = _one(conn, "SELECT id, data FROM incidents WHERE problem=? AND ref=?", problem, ref)
    if row:
        data = {**json.loads(row["data"]), "outcome": text}
        conn.execute("UPDATE incidents SET data=? WHERE id=?", (json.dumps(data, ensure_ascii=False), row["id"]))


# ---------------------------------------------------------------- evidence for Paytm
def _line(problem: str, d: dict[str, Any]) -> str:
    amt = d.get("amt") or ""
    if problem == "SOUNDBOX":
        what = {"stuck": "box online but silent", "offline": "box unreachable",
                "speaker": "announced but not audible (shopkeeper report)"}[d["kind"]]
        head = f"{amt} payment" if d.get("for") != "alarm" else "fake-QR alarm"
        return f"{head}: {what}" + (f"; {d['outcome']}" if d.get("outcome") else "")
    if problem == "BANK":
        head = f"{amt} (ref …{d.get('last4', '????')})"
        what = "failed at the bank" if d["kind"] == "failed" else f"pending beyond {d.get('secs', '?')}s"
        return f"{head}: {what}" + (f"; {d['outcome']}" if d.get("outcome") else "")
    tail = f"; {d['outcome']}" if d.get("outcome") else ""
    if d["kind"] == "missing":
        found = f"; the QR on the counter pays {d['vpa']}" if d.get("vpa") else ""
        return f"Customer said {amt} was paid; nothing reached the shop's account{found}{tail}"
    if d["kind"] == "wrong_account":
        return f"Customer receipt shows {amt or 'a payment'} to {d.get('vpa')}, not the shop{tail}"
    return f"Standee scanned: the QR pays {d.get('vpa', 'unknown')}, not the shop{tail}"


def _diagnosis(problem: str, kinds: Counter) -> tuple[str, str]:
    """(likely cause, what Paytm should do). Plain rules; worded as likely, never as certain."""
    if problem == "SOUNDBOX":
        if kinds["speaker"] >= max(kinds["stuck"], kinds["offline"], 1):
            return "Speaker is not audible although commands are confirmed", "Replace the speaker or the Soundbox"
        if kinds["offline"] > kinds["stuck"]:
            return ("Box loses power or network (no heartbeat)",
                    "Check the power adapter, battery and SIM signal; replace the box if it continues")
        also = f"; it also lost power or network {kinds['offline']} time(s)" if kinds["offline"] else ""
        return ("Box stays online but its payment session gets stuck; a remote reset fixes it" + also,
                "Check SIM network quality and firmware; replace the box if resets keep being needed")
    if problem == "BANK":
        if kinds["failed"] > kinds["late"]:
            return ("Payments fail at the bank repeatedly; a bank-side issue, not Paytm or the Soundbox",
                    "Shop advised to raise it with its bank; Paytm to check the bank link for this merchant")
        return ("Payments stay pending at the bank and clear later: the delay is on the bank side, "
                "not Paytm or the Soundbox",
                "Shop advised to raise it with its bank; Paytm to flag this bank's delays")
    return ("Customers' money is not reaching this shop; the QR may have been swapped",
            "Verify these payments and the accounts named, block any fraud account, replace the standee")


def _time_pattern(stamps: list[float]) -> str | None:
    """Name a two-hour band if most incidents fall in it."""
    # A time pattern means something only across several days, not within one busy hour.
    if len(stamps) < 3 or len({datetime.fromtimestamp(t).date() for t in stamps}) < 2:
        return None
    hours = Counter(datetime.fromtimestamp(t).hour for t in stamps)
    start, hits = max(((h, hours[h] + hours[(h + 1) % 24]) for h in range(24)), key=lambda x: x[1])
    if hits / len(stamps) < 0.6:
        return None
    return f"{hits} of {len(stamps)} between {start:02d}:00 and {(start + 2) % 24:02d}:00"


def evidence(conn: sqlite3.Connection, problem: str, complaint_id: str | None, since: float) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT * FROM incidents WHERE problem=? AND (complaint_id=? OR (complaint_id IS NULL AND ts>=?)) ORDER BY ts",
        (problem, complaint_id, since)).fetchall()
    facts = [json.loads(r["data"]) for r in rows]
    cause, action = _diagnosis(problem, Counter(f["kind"] for f in facts))
    paise = sum(f.get("paise", 0) for f in facts)
    return {
        "problem": problem,
        "title": PROBLEMS[problem][0],
        "count": len(rows),
        "first": _hhmm(rows[0]["ts"]) if rows else None,
        "last": _hhmm(rows[-1]["ts"]) if rows else None,
        "incidents": [{"ts": r["ts"], "text": _line(problem, f)} for r, f in zip(rows, facts)],
        "cause": cause,
        "action": action,
        "pattern": _time_pattern([r["ts"] for r in rows]),
        "impact": f"{messages.rupees(paise)} across {sum(1 for f in facts if f.get('paise'))} payments" if paise else None,
        "device": config.DEVICE_ID,
        "merchant": f"{config.MERCHANT_NAME} ({config.MERCHANT_ID})",
    }


# ---------------------------------------------------------------- the agent's turn
def _unfiled(conn: sqlite3.Connection, problem: str, now: float) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM incidents WHERE problem=? AND complaint_id IS NULL AND ts>=? ORDER BY ts",
                        (problem, now - config.CARE_WINDOW)).fetchall()


def _file_ticket(conn: sqlite3.Connection, now: float, complaint, note: str | None = None) -> None:
    ev = evidence(conn, complaint["problem"], complaint["id"], 0)
    ev.update(ref=complaint["ref"], consent=json.loads(complaint["data"]).get("consent"), note=note)
    open_ticket = _one(conn, "SELECT id FROM tickets WHERE type='COMPLAINT' AND ref=? AND status='OPEN'", complaint["id"])
    blob = json.dumps(ev, ensure_ascii=False)
    if open_ticket:
        conn.execute("UPDATE tickets SET data=? WHERE id=?", (blob, open_ticket["id"]))
    else:
        conn.execute("INSERT INTO tickets VALUES (?,?,?,'OPEN',?,?)",
                     (store.new_id("tkt"), "COMPLAINT", complaint["id"], blob, now))


def _set(conn: sqlite3.Connection, complaint_id: str, **fields: Any) -> None:
    columns = ",".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE complaints SET {columns} WHERE id=?", (*fields.values(), complaint_id))


def tick(conn: sqlite3.Connection, now: float, quiet: bool) -> None:
    asking = _one(conn, "SELECT * FROM complaints WHERE state='ASKING'")
    if asking and now - asking["asked_ts"] > config.CARE_ASK_TTL:
        _set(conn, asking["id"], state="SNOOZED", answered_ts=now, snooze_until=now + config.CARE_SNOOZE,
             outcome="no answer, nothing sent")
        store.audit(conn, now, "CARE_NO_ANSWER", complaint=asking["id"])
        asking = None

    for problem, (_, threshold) in PROBLEMS.items():
        active = _one(conn, "SELECT * FROM complaints WHERE problem=? AND state IN ('ASKING','FILED','VERIFYING')",
                      problem)
        fresh = _unfiled(conn, problem, now)
        if active and active["state"] in ("FILED", "VERIFYING") and fresh:
            # New evidence joins the complaint already with Paytm; the shopkeeper is not asked again.
            conn.execute("UPDATE incidents SET complaint_id=? WHERE problem=? AND complaint_id IS NULL",
                         (active["id"], problem))
            note = None
            if active["state"] == "VERIFYING":
                note = f"Problem returned after Paytm marked it fixed ({_hhmm(now)})"
                _set(conn, active["id"], state="FILED", verify_until=None, reopened=active["reopened"] + 1,
                     updated_ts=now)
                store.audit(conn, now, "CARE_REOPENED", complaint=active["id"])
            _file_ticket(conn, now, _one(conn, "SELECT * FROM complaints WHERE id=?", active["id"]), note)
            continue
        if active and active["state"] == "VERIFYING" and now >= active["verify_until"]:
            _set(conn, active["id"], state="FIXED", updated_ts=now)
            store.audit(conn, now, "CARE_FIX_HELD", complaint=active["id"])
            continue
        if active or asking or not quiet or len(fresh) < threshold:
            continue
        last = _one(conn, "SELECT * FROM complaints WHERE problem=? AND state='SNOOZED' ORDER BY answered_ts DESC "
                          "LIMIT 1", problem)
        if last and (now < last["snooze_until"] or not any(r["ts"] > last["answered_ts"] for r in fresh)):
            continue  # asked before: wait for the snooze to end and for new evidence
        complaint_id = store.new_id("cmp")
        conn.execute(
            "INSERT INTO complaints (id, ref, problem, state, count, asked_ts, updated_ts, data) "
            "VALUES (?,?,?,'ASKING',?,?,?, '{}')",
            (complaint_id, f"DR{random.randrange(100000, 999999)}", problem, len(fresh), now, now))
        store.audit(conn, now, "CARE_ASKED", complaint=complaint_id, problem=problem, count=len(fresh))
        asking = _one(conn, "SELECT * FROM complaints WHERE id=?", complaint_id)


def answer(conn: sqlite3.Connection, now: float, complaint_id: str | None, send: bool, via: str) -> str:
    """The shopkeeper's answer. Returns the complaint id it applied to."""
    row = _one(conn, "SELECT * FROM complaints WHERE state='ASKING'" + (" AND id=?" if complaint_id else ""),
               *([complaint_id] if complaint_id else []))
    if row is None:
        raise LookupError("There is no question waiting for an answer")
    if not send:
        _set(conn, row["id"], state="SNOOZED", answered_ts=now, snooze_until=now + config.CARE_SNOOZE,
             outcome=f"shopkeeper said later ({via})", updated_ts=now)
        store.audit(conn, now, "CARE_LATER", complaint=row["id"], via=via)
        return row["id"]
    conn.execute("UPDATE incidents SET complaint_id=? WHERE problem=? AND complaint_id IS NULL AND ts>=?",
                 (row["id"], row["problem"], now - config.CARE_WINDOW))
    consent = f"Shopkeeper approved by {via} at {_hhmm(now)}"
    _set(conn, row["id"], state="FILED", answered_ts=now, filed_ts=now, updated_ts=now,
         data=json.dumps({"consent": consent}, ensure_ascii=False))
    _file_ticket(conn, now, _one(conn, "SELECT * FROM complaints WHERE id=?", row["id"]))
    store.audit(conn, now, "CARE_FILED", complaint=row["id"], via=via)
    return row["id"]


def paytm_fixed(conn: sqlite3.Connection, now: float, complaint_id: str) -> None:
    """Paytm says it is fixed. Drishti does not take that on trust: it watches for the problem to return."""
    _set(conn, complaint_id, state="VERIFYING", fixed_ts=now, verify_until=now + config.CARE_VERIFY, updated_ts=now)


# ---------------------------------------------------------------- what the screens show
def view(conn: sqlite3.Connection, now: float, lang: str) -> dict[str, Any]:
    watch = []
    for problem, (label, threshold) in PROBLEMS.items():
        active = _one(conn, "SELECT state, ref, verify_until FROM complaints WHERE problem=? AND state IN "
                            "('ASKING','FILED','VERIFYING') ", problem)
        week = _one(conn, "SELECT COUNT(*) AS c FROM incidents WHERE problem=? AND ts>=?",
                    problem, now - config.CARE_WINDOW)["c"]
        watch.append({"problem": problem, "label": label, "count": week, "threshold": threshold,
                      "state": active["state"] if active else "WATCHING",
                      "ref": active["ref"] if active else None,
                      "verify_left": max(0, int(active["verify_until"] - now)) if active and active["verify_until"] else None})

    ask = None
    row = _one(conn, "SELECT * FROM complaints WHERE state='ASKING'")
    if row:
        ev = evidence(conn, row["problem"], row["id"], now - config.CARE_WINDOW)
        ask = {"id": row["id"], "ts": row["asked_ts"], "problem": row["problem"], "count": ev["count"],
               "evidence": ev, **messages.render_care("ASK_" + row["problem"], {"count": ev["count"]}, lang)}

    # The latest change the shopkeeper should see, shown once on screen.
    update = None
    last = _one(conn, "SELECT * FROM complaints WHERE state IN ('FILED','VERIFYING','FIXED') "
                      "ORDER BY updated_ts DESC LIMIT 1")
    if last:
        code = {"FILED": "REOPENED" if last["reopened"] and last["fixed_ts"] else "FILED",
                "VERIFYING": "VERIFYING", "FIXED": "FIXED"}[last["state"]]
        update = {"id": f"{last['id']}:{code}:{last['reopened']}", "code": code, "ts": last["updated_ts"],
                  "ref": last["ref"], "problem": last["problem"],
                  **messages.render_care(code, {"ref": last["ref"][-4:]}, lang)}
    return {"watch": watch, "ask": ask, "update": update}
