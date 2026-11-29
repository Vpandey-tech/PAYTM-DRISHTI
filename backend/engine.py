"""Drishti's agent loop: notice → investigate → act → verify → close, or hand over to a human.

Every public method runs under one lock inside a transaction, and time always comes from the injected clock.
"""
from __future__ import annotations

import json
import random
import threading
import time
from datetime import datetime
from functools import wraps
from typing import Any, Callable

from nacl.signing import SigningKey

from backend import care, config, language, ledger, messages, rules, store
from backend.messages import clock as fmt_time, mask, rupees

DELIVERY_STATES = ("SENT", "REPAIRING", "RESENT")
PAYERS = ("arjun.mehta@okaxis", "sneha.k@oksbi", "rahul.verma@okicici", "priya.nair@okhdfcbank")


class Conflict(Exception):
    """The requested action is not allowed in the current state."""


def atomic(fn):
    @wraps(fn)
    def inner(self, *args, **kwargs):
        with self.lock, store.tx(self.conn):
            return fn(self, *args, **kwargs)
    return inner


class Engine:
    def __init__(self, db_path: str, key: SigningKey, now: Callable[[], float] = time.time) -> None:
        self.conn = store.connect(db_path)
        self.key = key
        self.now = now
        self.lock = threading.RLock()
        # Existing data is kept, so watchers and open cases survive a restart.
        if not self.conn.execute("SELECT 1 FROM device").fetchone():
            self.reset()

    # ------------------------------------------------------------------ setup
    @atomic
    def reset(self) -> None:
        now = self.now()
        box = self.conn.execute("SELECT * FROM device").fetchone()
        for table in store.TABLES:
            self.conn.execute(f"DELETE FROM {table}")
        self.conn.execute(
            "INSERT INTO device (id,merchant_id,merchant_name,bound_vpa,box_id,box_seen,reset_wanted,reset_done) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (config.DEVICE_ID, config.MERCHANT_ID, config.MERCHANT_NAME, config.BOUND_VPA,
             box["box_id"] if box else None, box["box_seen"] if box else 0,
             box["reset_wanted"] if box else 0, box["reset_done"] if box else 0),
        )
        # History: an old payment that was never announced. It must never be announced as new.
        self._add_payment("100000000077", 77700, "old.customer@okaxis", "SETTLED", now - 7200)
        store.audit(self.conn, now, "RESET")

    # ------------------------------------------------------------------ small helpers
    def _one(self, sql: str, *args: Any):
        return self.conn.execute(sql, args).fetchone()

    def _device(self):
        return self._one("SELECT * FROM device WHERE id=?", config.DEVICE_ID)

    def _payment(self, rrn: str):
        return self._one("SELECT * FROM payments WHERE rrn=?", rrn)

    def _box_age(self) -> float:
        return self.now() - self._device()["box_seen"]

    def _add_payment(self, rrn: str, amount: int, payer: str, status: str, at: float) -> None:
        self.conn.execute(
            "INSERT INTO payments VALUES (?,?,?,?,?,?,?,?,?)",
            (rrn, config.MERCHANT_ID, amount, payer, config.BOUND_VPA, status,
             "SETTLED" if status == "SETTLED" else "PENDING", at, at if status == "SETTLED" else None),
        )

    def _facts(self, pay) -> dict[str, Any]:
        return {"rrn": pay["rrn"], "amt": rupees(pay["amount_paise"]), "payer": mask(pay["payer_vpa"]),
                "time": fmt_time(pay["settled_ts"] or pay["created_ts"])}

    def _step(self, case_id: str, code: str, **data: Any) -> None:
        self.conn.execute("INSERT INTO steps (case_id,ts,code,data) VALUES (?,?,?,?)",
                          (case_id, self.now(), code, json.dumps(data, ensure_ascii=False)))
        store.audit(self.conn, self.now(), code, case_id=case_id, **data)

    def _next_rev(self) -> int:
        return self._one("SELECT COALESCE(MAX(rev),0)+1 AS r FROM cases")["r"]

    def _new_case(self, kind: str, ref: str | None, state: str, verdict: str, code: str,
                  data: dict[str, Any], visible: bool = True) -> str:
        case_id = store.new_id("case")
        now = self.now()
        self.conn.execute(
            "INSERT INTO cases (id,kind,ref,state,verdict,code,data,visible,created_ts,updated_ts,rev) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (case_id, kind, ref, state, verdict, code, json.dumps(data, ensure_ascii=False), int(visible),
             now, now, self._next_rev()),
        )
        return case_id

    def _update(self, case_id: str, **fields: Any) -> None:
        """Change a case. A visible change moves it to the front of the screen."""
        if "data" in fields:
            fields["data"] = json.dumps(fields["data"], ensure_ascii=False)
        fields["updated_ts"] = self.now()
        bump = fields.pop("bump", None)  # False: update quietly, without moving it to the front (and speaking it)
        if bump if bump is not None else fields.get("visible", True):
            fields["rev"] = self._next_rev()
        columns = ",".join(f"{k}=?" for k in fields)
        self.conn.execute(f"UPDATE cases SET {columns} WHERE id=?", (*fields.values(), case_id))

    def _track(self, case_id: str, command_id: str, timeout: float) -> None:
        self.conn.execute("UPDATE cases SET command_id=?, deadline=? WHERE id=?",
                          (command_id, self.now() + timeout, case_id))

    def _case_for(self, kind: str, ref: str):
        return self._one("SELECT * FROM cases WHERE kind=? AND ref=?", kind, ref)

    def _ticket(self, kind: str, ref: str, case_id: str, /, **data: Any) -> None:
        if self._one("SELECT 1 FROM tickets WHERE type=? AND ref=? AND status='OPEN'", kind, ref):
            return
        self.conn.execute("INSERT INTO tickets VALUES (?,?,?,'OPEN',?,?)",
                          (store.new_id("tkt"), kind, ref, json.dumps({**data, "case": case_id}, ensure_ascii=False),
                           self.now()))
        self._step(case_id, "ESCALATED", ticket=kind.lower())

    def _close_tickets(self, kind: str, ref: str) -> None:
        self.conn.execute("UPDATE tickets SET status='DONE' WHERE type=? AND ref=? AND status='OPEN'", (kind, ref))

    def _supersede(self, command_id: str) -> None:
        self.conn.execute("UPDATE commands SET status='EXPIRED' WHERE id=? AND status IN ('QUEUED','SENT')",
                          (command_id,))

    # ------------------------------------------------------------------ opening work
    def _deliver(self, rrn: str, visible: bool) -> str:
        """Send an announcement for a settled payment and start tracking its confirmation."""
        pay = self._payment(rrn)
        case = self._case_for("delivery", rrn)
        if case and case["state"] in (*DELIVERY_STATES, "DONE", "ESCALATED"):
            return case["id"]
        command = ledger.mint_chime(self.conn, self.key, rrn, self.now())
        if command is None:
            raise Conflict("This payment is not eligible for an announcement")
        data = self._facts(pay)
        case_id = self._new_case("delivery", rrn, "SENT", "GIVE", "SENDING", data, visible)
        self._step(case_id, "PAID", amt=data["amt"])
        self._track(case_id, command, config.ACK_TIMEOUT)
        self._step(case_id, "PUSHED")
        return case_id

    def _watch_bank(self, rrn: str) -> str:
        case = self._case_for("bank", rrn)
        if case:
            return case["id"]
        case_id = self._new_case("bank", rrn, "WATCHING", "WAIT", "PENDING", self._facts(self._payment(rrn)))
        self.conn.execute("UPDATE cases SET deadline=? WHERE id=?", (self.now() + config.BANK_TIMEOUT, case_id))
        self._step(case_id, "WATCHING")
        return case_id

    # ------------------------------------------------------------------ demo world
    @atomic
    def customer_pays(self, amount_paise: int, kind: str) -> dict[str, Any]:
        """Stand-in for the UPI switch. A fake-QR payment never reaches Paytm, so nothing is recorded."""
        if kind == "fake_qr":
            return {"recorded": False}
        status = {"success": "SETTLED", "pending": "DEEMED_APPROVED"}[kind]
        count = self._one("SELECT COUNT(*) AS c FROM payments")["c"]
        rrn = f"{random.randrange(10**7, 10**8)}{(7741 + (count - 1) * 1151) % 10000:04d}"
        self._add_payment(rrn, amount_paise, PAYERS[(count - 1) % len(PAYERS)], status, self.now())
        if status == "SETTLED":
            self._deliver(rrn, visible=True)  # shown at once, so the screen always reflects every payment
        else:
            self._watch_bank(rrn)
        return {"recorded": True, "rrn": rrn}

    @atomic
    def bank_answers(self, success: bool) -> dict[str, Any]:
        """Change only the bank's own record. Drishti has to notice by itself."""
        row = self._one("SELECT rrn FROM payments WHERE status='DEEMED_APPROVED' AND bank_status='PENDING' "
                        "ORDER BY created_ts LIMIT 1")
        if not row:
            raise Conflict("No payment is waiting at the bank")
        self.conn.execute("UPDATE payments SET bank_status=? WHERE rrn=?",
                          ("SETTLED" if success else "FAILED", row["rrn"]))
        return {"rrn": row["rrn"]}

    # ------------------------------------------------------------------ the box
    @atomic
    def set_box_mode(self, mode: str) -> None:
        """Simulate the Soundbox working, holding a stuck push session, or being powered off."""
        self.conn.execute("UPDATE device SET sim_mode=?, stale_since=reset_wanted WHERE id=?", (mode, config.DEVICE_ID))

    @atomic
    def box_sync(self, box_id: str, claim: bool, acks: list[dict[str, Any]], public_key: str | None = None,
                 attack_results: dict[str, Any] | None = None) -> dict[str, Any]:
        now = self.now()
        dev = self._device()
        reply = {"active": False, "rekey": False, "mode": dev["sim_mode"], "commands": [], "now": now,
                 "attack": None}
        if public_key is not None and public_key != bytes(self.key.verify_key).hex():
            return {**reply, "rekey": True}  # a box paired with an old key must pair again before anything else
        # Only an explicit claim moves the session: another tab can never take over just because this one is quiet.
        if not claim and dev["box_id"] not in (None, box_id):
            return reply
        reply["active"] = True
        self.conn.execute("UPDATE device SET box_id=? WHERE id=?", (box_id, config.DEVICE_ID))
        if dev["sim_mode"] == "off":
            return reply  # a powered-off box sends no heartbeat and receives nothing
        self.conn.execute("UPDATE device SET box_seen=? WHERE id=?", (now, config.DEVICE_ID))
        if dev["sim_mode"] == "stale":
            if dev["reset_wanted"] > dev["stale_since"]:  # the remote reset arrived: the session reconnects
                self.conn.execute("UPDATE device SET sim_mode='ok', reset_done=reset_wanted WHERE id=?",
                                  (config.DEVICE_ID,))
                reply["mode"] = "ok"
            return reply  # a stuck session drops commands
        self.conn.execute("UPDATE device SET reset_done=reset_wanted WHERE id=?", (config.DEVICE_ID,))
        for ack in acks[:20]:
            self._receive_ack(ack)
        attack = json.loads(dev["attack"]) if dev["attack"] else None
        if attack and attack["results"] is None:
            if attack_results and attack_results.get("id") == attack["id"]:
                attack["results"] = attack_results["results"]
                self.conn.execute("UPDATE device SET attack=? WHERE id=?",
                                  (json.dumps(attack, ensure_ascii=False), config.DEVICE_ID))
            else:
                reply["attack"] = {"id": attack["id"], "samples": attack["samples"]}
        ledger.expire_commands(self.conn, now)
        rows = self.conn.execute(
            "SELECT id,payload,sig FROM commands WHERE status IN ('QUEUED','SENT') ORDER BY created_ts").fetchall()
        self.conn.execute("UPDATE commands SET status='SENT' WHERE status='QUEUED'")
        reply["commands"] = [dict(r) for r in rows]
        return reply

    def _receive_ack(self, ack: dict[str, Any]) -> None:
        cmd = self._one("SELECT * FROM commands WHERE id=? AND jti=?", ack.get("id"), ack.get("jti"))
        if cmd is None or cmd["status"] == "ACKED":
            return  # unknown, or already confirmed: a later report can never undo a confirmation
        if ack.get("ok") is True:
            if cmd["kind"] == "CHIME":
                if self._one("SELECT 1 FROM commands WHERE kind='CHIME' AND rrn=? AND status='ACKED'", cmd["rrn"]):
                    return
                self.conn.execute("UPDATE commands SET status='EXPIRED' WHERE kind='CHIME' AND rrn=? AND id<>? "
                                  "AND status IN ('QUEUED','SENT')", (cmd["rrn"], cmd["id"]))
            self.conn.execute("UPDATE commands SET status='ACKED', acked_ts=? WHERE id=?", (self.now(), cmd["id"]))
            store.audit(self.conn, self.now(), "BOX_ACK", command_id=cmd["id"])
        elif cmd["status"] in ("QUEUED", "SENT"):
            self.conn.execute("UPDATE commands SET status='REJECTED' WHERE id=?", (cmd["id"],))
            case = self._one("SELECT id FROM cases WHERE command_id=?", cmd["id"])
            if case:
                self._step(case["id"], "REJECTED", reason=str(ack.get("code", "UNKNOWN"))[:40])

    # ------------------------------------------------------------------ autonomy
    @atomic
    def tick(self) -> None:
        ledger.expire_commands(self.conn, self.now())
        for case in self.conn.execute(
                "SELECT * FROM cases WHERE kind='bank' AND state IN ('WATCHING','OVERDUE')").fetchall():
            self._tick_bank(case)
        self._batch_stuck_payments()
        for case in self.conn.execute(
                "SELECT * FROM cases WHERE command_id IS NOT NULL "
                "AND state IN ('SENT','REPAIRING','RESENT','ESCALATED')").fetchall():
            self._tick_delivery(case)
        care.tick(self.conn, self.now(), self._quiet())

    def _acked(self, case) -> bool:
        column, kind = ("rrn", "CHIME") if case["kind"] == "delivery" else ("scan_id", "SIREN")
        return bool(self._one(f"SELECT 1 FROM commands WHERE kind=? AND {column}=? AND status='ACKED'",
                              kind, case["ref"]))

    def _tick_delivery(self, case) -> None:
        now = self.now()
        chime = case["kind"] == "delivery"
        data = json.loads(case["data"])
        if self._acked(case):
            self._step(case["id"], "CONFIRMED")
            secs = now - case["created_ts"]
            care.outcome(self.conn, "SOUNDBOX", case["id"],
                         f"technician called; announced when the box came back after {secs:.0f}s"
                         if data.get("was_gone") else f"fixed by Drishti in {secs:.0f}s (remote reset and resend)")
            self._update(case["id"], state="DONE", code="ANNOUNCED" if chime else "SIREN_ON",
                         verdict="GIVE" if chime else "HOLD", visible=case["visible"])
            self._close_tickets("TECHNICIAN", config.DEVICE_ID)
            return

        state = case["state"]
        command = self._one("SELECT status FROM commands WHERE id=?", case["command_id"])
        refused = command is not None and command["status"] == "REJECTED"

        if state == "SENT" and (now >= case["deadline"] or refused):
            self._step(case["id"], "NO_ACK", secs=int(config.ACK_TIMEOUT))
            age = self._box_age()
            if age <= config.BOX_ALIVE:
                self._step(case["id"], "BOX_ALIVE", age=f"{age:.1f}")
            else:
                self._step(case["id"], "BOX_GONE", age=f"{age:.0f}s ago" if age < 86400 else "never")
            pay = self._payment(case["ref"]) if chime else None
            care.record(self.conn, now, "SOUNDBOX", case["id"], kind="stuck" if age <= config.BOX_ALIVE else "offline",
                        amt=data.get("amt"), paise=pay["amount_paise"] if pay else 0,
                        **({} if chime else {"for": "alarm"}))
            self._supersede(case["command_id"])  # only a freshly signed command is accepted after the repair
            self.conn.execute("UPDATE device SET reset_wanted=reset_wanted+1 WHERE id=?", (config.DEVICE_ID,))
            data["reset_epoch"] = self._device()["reset_wanted"]
            self._update(case["id"], state="REPAIRING", code="FIXING" if chime else "SIREN_SENDING", visible=1,
                         data=data, deadline=now + config.REPAIR_TIMEOUT)
            self._step(case["id"], "RESET")
        elif state == "REPAIRING":
            if self._box_age() <= config.BOX_ALIVE and self._device()["reset_done"] >= data.get("reset_epoch", 0):
                self._step(case["id"], "RESET_OK")
                self._resend(case, data, "RESENT")
            elif now >= case["deadline"]:
                self._escalate(case, data)
        elif state == "RESENT" and (now >= case["deadline"] or refused):
            self._escalate(case, data)
        elif state == "ESCALATED" and chime and data.get("was_gone") and not data.get("retried"):
            if self._box_age() <= config.BOX_ALIVE:
                # Power is back. A fresh payment is announced now; an older one is reported, never announced as new.
                data["retried"] = True
                self._step(case["id"], "BOX_BACK")
                if now - self._payment(case["ref"])["settled_ts"] <= config.FRESH_WINDOW:
                    self._resend(case, data, "RESENT")
                else:
                    self._update(case["id"], state="DONE", code="BOX_BACK_LATE", verdict="INFO", data=data, visible=1)
                    self._close_tickets("TECHNICIAN", config.DEVICE_ID)
            elif not data.get("tech") and now - data.get("off_since", now) >= config.OFFLINE_GRACE:
                self._step(case["id"], "STILL_OFF", secs=int(config.OFFLINE_GRACE))
                self._call_technician(case, data, f"box off for over {int(config.OFFLINE_GRACE)}s")

    def _resend(self, case, data: dict[str, Any], step: str) -> None:
        chime = case["kind"] == "delivery"
        self._supersede(case["command_id"])
        mint = ledger.mint_chime if chime else ledger.mint_siren
        command = mint(self.conn, self.key, case["ref"], self.now())
        if command is None:
            self._escalate(case, data)
            return
        self._update(case["id"], state="RESENT", code="FIXING" if chime else "SIREN_SENDING",
                     verdict="GIVE" if chime else "HOLD", data=data, visible=1)
        self._track(case["id"], command, config.ACK_TIMEOUT)
        self._step(case["id"], step)

    def _escalate(self, case, data: dict[str, Any]) -> None:
        chime = case["kind"] == "delivery"
        data["was_gone"] = self._box_age() > config.BOX_ALIVE
        self._supersede(case["command_id"])
        if chime and data["was_gone"]:
            # Off, not broken: the money is safe, the announcement waits for power, and the shopkeeper checks
            # the plug first. A technician is called only if it stays off.
            data["off_since"] = self._device()["box_seen"] or self.now()  # a box never seen counts from now
            self._update(case["id"], state="ESCALATED", code="BOX_OFF", verdict="GIVE", data=data, visible=1)
            self._step(case["id"], "POWER_CHECK", secs=int(config.OFFLINE_GRACE))
            care.outcome(self.conn, "SOUNDBOX", case["id"], "box was off; announcement held until it is back")
            return
        self._call_technician(case, data, "box did not respond to a reset")

    def _call_technician(self, case, data: dict[str, Any], why: str) -> None:
        chime = case["kind"] == "delivery"
        data["tech"] = True
        self._update(case["id"], state="ESCALATED", code="BOX_DEAD" if chime else "SIREN_FAILED",
                     verdict="HUMAN" if chime else "HOLD", data=data, visible=1)
        seen = self._device()["box_seen"]
        sent = self._one("SELECT 1 FROM tickets WHERE type='TECHNICIAN' AND ref=? AND status='DONE' AND created_ts>?",
                         config.DEVICE_ID, seen)
        if sent:  # a technician is already on the way for this outage: do not send another
            self._step(case["id"], "TECH_ALREADY")
            self._update(case["id"], code="TECH_SENT", visible=1)
            return
        waiting = self._one("SELECT COUNT(*) AS c FROM cases WHERE kind='delivery' AND state='ESCALATED'")["c"]
        self._ticket("TECHNICIAN", config.DEVICE_ID, case["id"], device=config.DEVICE_ID, amt=data.get("amt"),
                     proof=f"{why}; last heartbeat {fmt_time(seen) if seen else 'never'}; "
                           f"{waiting} announcement(s) waiting")
        care.outcome(self.conn, "SOUNDBOX", case["id"], f"{why}; technician ticket opened")

    def _tick_bank(self, case) -> None:
        now, rrn = self.now(), case["ref"]
        bank = self._payment(rrn)["bank_status"]
        if bank == "SETTLED":
            won = self.conn.execute(
                "UPDATE payments SET status='SETTLED', settled_ts=? WHERE rrn=? AND status='DEEMED_APPROVED'",
                (now, rrn)).rowcount
            if won and json.loads(case["data"]).get("batch"):
                care.outcome(self.conn, "BANK", rrn, "cleared after the bank report")
                self._step(case["id"], "BATCH_CLEARED")
                self._update(case["id"], state="DONE", code="BANK_CLEARED", verdict="GIVE", visible=0)
                self._note_batch(json.loads(case["data"])["batch"], rrn, "cleared")
            elif won:
                care.outcome(self.conn, "BANK", rrn, f"cleared after {(now - case['created_ts']) / 60:.1f} min")
                self._step(case["id"], "BANK_OK")
                self._update(case["id"], state="DONE", code="BANK_CLEARED", verdict="GIVE")
                self._close_tickets("BANK", rrn)
                self._deliver(rrn, visible=True)
        elif bank == "FAILED":
            won = self.conn.execute(
                "UPDATE payments SET status='FAILED' WHERE rrn=? AND status='DEEMED_APPROVED'", (rrn,)).rowcount
            if won and json.loads(case["data"]).get("batch"):
                self._note_batch(json.loads(case["data"])["batch"], rrn, "failed")
            if won:
                self._bank_incident(case, "failed")
                care.outcome(self.conn, "BANK", rrn, "failed after waiting at the bank")
                self._step(case["id"], "BANK_FAIL")
                self._update(case["id"], state="DONE", code="FAILED", verdict="HOLD")
                self._close_tickets("BANK", rrn)
        elif case["state"] == "WATCHING" and now >= case["deadline"]:
            self._step(case["id"], "BANK_LATE", secs=int(config.BANK_TIMEOUT))
            self._bank_incident(case, "late")
            # The first late payment is announced; later ones wait quietly, since they may go out as one batch report.
            others = self._one("SELECT COUNT(*) AS c FROM cases WHERE kind='bank' AND id<>? AND state='OVERDUE' "
                               "AND data NOT LIKE '%\"batch\"%'", case["id"])["c"]
            self._update(case["id"], state="OVERDUE", code="BANK_OVERDUE", verdict="HUMAN", bump=others == 0)
            self._ticket("BANK", rrn, case["id"], **json.loads(case["data"]))
        elif case["state"] == "OVERDUE":
            # One status check a day, written to the log, until the bank answers.
            data = json.loads(case["data"])
            days = data.get("days", 0)
            if now >= case["deadline"] + (days + 1) * config.BANK_DAY:
                data["days"] = days + 1
                self._step(case["id"], "BANK_DAY", day=data["days"])
                advise = data["days"] >= config.BANK_REPORT_DAYS and not data.get("advised") and not data.get("batch")
                if advise:
                    data["advised"] = True
                    self._step(case["id"], "BANK_ADVICE")
                    self.conn.execute("UPDATE tickets SET data=? WHERE type='BANK' AND ref=? AND status='OPEN'",
                                      (json.dumps({**data, "proof": f"pending {data['days']} days; shop told to "
                                                   "contact its bank"}, ensure_ascii=False), rrn))
                # A daily check is only logged; the shopkeeper hears about it once, when there is advice.
                self._update(case["id"], data=data, bump=advise, **({"code": "BANK_STUCK"} if advise else {}))

    def _note_batch(self, batch: str, rrn: str, result: str) -> None:
        row = self._one("SELECT * FROM tickets WHERE type='BANK' AND ref=? ORDER BY created_ts DESC LIMIT 1", f"batch:{batch}")
        if row:
            data = json.loads(row["data"])
            for item in data.get("payments", []):
                if item["last4"] == rrn[-4:]:
                    item["result"] = result
            self.conn.execute("UPDATE tickets SET data=? WHERE id=?", (json.dumps(data, ensure_ascii=False), row["id"]))

    def _batch_stuck_payments(self) -> None:
        """Three or more payments late at the bank: one report for all of them, then quiet."""
        late = [c for c in self.conn.execute("SELECT * FROM cases WHERE kind='bank' AND state='OVERDUE' "
                                             "ORDER BY created_ts").fetchall()
                if not json.loads(c["data"]).get("batch")]
        if len(late) < config.BANK_BATCH:
            return
        now = self.now()
        batch = f"BR{random.randrange(100000, 999999)}"
        items = [{**json.loads(c["data"]), "last4": c["ref"][-4:], "since": fmt_time(c["created_ts"])} for c in late]
        total = rupees(sum(self._payment(c["ref"])["amount_paise"] for c in late))
        listing = ", ".join(f"{i['amt']} …{i['last4']}" for i in items)
        summary = self._new_case("bank_batch", batch, "DONE", "HUMAN", "BANK_BATCH",
                                 {"count": len(items), "total": total, "batch": batch, "list": listing})
        self._step(summary, "BATCH_SENT", count=len(items), list=listing)
        self.conn.execute("INSERT INTO tickets VALUES (?,?,?,'OPEN',?,?)", (
            store.new_id("tkt"), "BANK", f"batch:{batch}", json.dumps({
                "case": summary, "batch": batch, "amt": total, "count": len(items),
                "proof": f"bank report: {listing}", "payments": items}, ensure_ascii=False), now))
        for c in late:
            data = {**json.loads(c["data"]), "batch": batch}
            self._step(c["id"], "BATCHED", batch=batch)
            self._update(c["id"], data=data, visible=0)
            self._close_tickets("BANK", c["ref"])  # merged into the one report
        store.audit(self.conn, now, "BANK_BATCH", batch=batch, count=len(items))

    def _bank_incident(self, case, kind: str) -> None:
        pay = self._payment(case["ref"])
        care.record(self.conn, self.now(), "BANK", case["ref"], kind=kind, amt=rupees(pay["amount_paise"]),
                    paise=pay["amount_paise"], last4=case["ref"][-4:], secs=int(config.BANK_TIMEOUT))

    def _quiet(self) -> bool:
        """No customer is being served: nothing in flight and nothing on screen changed just now."""
        now = self.now()
        busy = self._one(
            "SELECT 1 FROM cases WHERE (state IN ('SENT','REPAIRING','RESENT','WATCHING')) "
            "OR (state='CONFIRM' AND updated_ts>?) OR (visible=1 AND updated_ts>?) LIMIT 1",
            now - config.SCAN_TTL, now - config.CARE_QUIET)
        return busy is None

    # ------------------------------------------------------------------ the shopkeeper
    def _say(self, code: str, verdict: str, data: dict[str, Any], asked: str, result: str) -> str:
        case_id = self._new_case("ask", None, "DONE", verdict, code, data)
        self._step(case_id, "ASKED", text=asked)
        self._step(case_id, "LEDGER", result=result)
        return case_id

    @atomic
    def ask(self, text: str, speech_code: str | None = None) -> list[str]:
        text = (text or "").strip()[:300]
        spoken_in = language.detect(text, speech_code, self._device()["lang"])
        self.conn.execute("UPDATE device SET lang=? WHERE id=?", (spoken_in, config.DEVICE_ID))
        if language.confirms_alarm(text):
            waiting = self._one("SELECT ref FROM cases WHERE kind='qr' AND state='CONFIRM' ORDER BY rev DESC LIMIT 1")
            if waiting:
                return [self.confirm_fake_qr(waiting["ref"])]
        claims = language.parse(text)
        reply = language.care_reply(text)
        if (reply or language.confirms_alarm(text)) and not any(c.amount_paise or c.last4 for c in claims):
            # "send" / "alarm bajao" with no amount is an answer, never a payment question.
            if reply and self._one("SELECT 1 FROM complaints WHERE state='ASKING'"):
                care.answer(self.conn, self.now(), None, reply == "send", "voice")
            return []  # nothing was waiting for it (already answered by tap): stay quiet
        digits = language.digits_only_reply(text)
        if digits:
            pending = self._one("SELECT * FROM cases WHERE code='WHICH_ONE' AND updated_ts>=? ORDER BY rev DESC LIMIT 1",
                                self.now() - config.ASK_MEMORY)
            if pending:
                data = json.loads(pending["data"])
                # Right after "which one?", four digits are the answer, even if no payment has them.
                # ("1200 rupaye aaye" names money, so it stays a new payment question.)
                recent_amount = any(c.amount_paise and self._one(
                    "SELECT 1 FROM payments WHERE amount_paise=? AND created_ts>=?", c.amount_paise,
                    self.now() - config.FRESH_WINDOW) for c in claims)
                if digits in {o["last4"] for o in data["options"]} or not (language.mentions_money(text) or recent_amount):
                    claims = [rules.Claim(data["amount_paise"], digits)]
        broken = language.speaker_is_broken(text)
        return [self._answer(claim, text, broken) for claim in claims]

    def _answer(self, claim: rules.Claim, text: str, speaker_broken: bool) -> str:
        payments = self.conn.execute("SELECT * FROM payments").fetchall()
        announced = {r["rrn"] for r in self.conn.execute(
            "SELECT rrn FROM commands WHERE kind='CHIME' AND status='ACKED'")}
        flying = {r["ref"] for r in self.conn.execute(
            "SELECT ref FROM cases WHERE kind='delivery' AND state IN ('SENT','REPAIRING','RESENT')")}
        decision = rules.decide(claim, payments, merchant_id=config.MERCHANT_ID, bound_vpa=config.BOUND_VPA,
                                announced=announced, in_flight=flying, now=self.now(), window=config.FRESH_WINDOW)
        code, pay = decision.code, decision.payment
        claimed = rupees(claim.amount_paise) if claim.amount_paise is not None else None
        extra = {"claimed": claimed} if claimed else {}

        if code in ("DELIVER", "IN_FLIGHT", "PENDING"):
            rrn = pay["rrn"]
            case_id = self._watch_bank(rrn) if code == "PENDING" else self._deliver(rrn, visible=True)
            self._step(case_id, "ASKED", text=text)
            self._step(case_id, "LEDGER",
                       result=f"{rupees(pay['amount_paise'])} {pay['status']} from {mask(pay['payer_vpa'])}")
            self._update(case_id, visible=1)
            return case_id

        if code == "ALREADY":
            if speaker_broken:
                return self._speaker_ticket(pay["rrn"])
            acked = self._one("SELECT acked_ts FROM commands WHERE rrn=? AND status='ACKED'", pay["rrn"])
            data = {**self._facts(pay), "time": fmt_time(acked["acked_ts"]), "can_report": True, "suggest_scan": True}
            if claim.last4:
                # The shopkeeper picked a payment by its digits: it is real, but it was announced earlier.
                data.update(at=datetime.fromtimestamp(pay["settled_ts"]).strftime("%H:%M"), last4=claim.last4)
                return self._say("ALREADY_AT", "CHECK", data, text,
                                 f"…{claim.last4} is {data['amt']} at {data['at']}, already announced")
            return self._say(code, "CHECK", data, text, f"{data['amt']} already announced; no newer payment")
        if code == "WHICH_ONE":
            options = [{"last4": p["rrn"][-4:], "payer": mask(p["payer_vpa"]), "time": fmt_time(p["created_ts"])}
                       for p in decision.options]
            data = {**extra, "count": len(options), "options": options,
                    "amount_paise": decision.options[0]["amount_paise"]}
            return self._say(code, "ASK", data, text, f"{len(options)} matching payments; not guessing")
        if code == "NEED_AMOUNT":
            return self._say(code, "ASK", {}, text, "no amount heard")

        data = dict(extra)
        if pay is not None:
            data.update(self._facts(pay))
            data["vpa"] = pay["payee_vpa"]
        if code == "FAILED":
            return self._say(code, "HOLD", data, text, "payment FAILED")
        data["suggest_scan"] = code in ("NOT_FOUND", "STALE", "WRONG_ACCOUNT")
        if code == "DIGITS_MISMATCH" and claim.last4:
            data.update(last4=claim.last4, digits=" ".join(claim.last4))
        if code in ("NOT_FOUND", "WRONG_ACCOUNT") and claim.amount_paise:
            # A customer says they paid, but nothing reached this shop. One person asking twice counts once.
            care.record(self.conn, self.now(), "QR", f"claim:{claim.amount_paise}:{int(self.now() // 300)}",
                        kind="missing", amt=claimed, paise=claim.amount_paise)
        result = {"NOT_FOUND": "no matching payment", "STALE": "only an old payment matches",
                  "DIGITS_MISMATCH": "digits match no payment", "AMOUNT_MISMATCH": "amount differs from ledger",
                  "OTHER_SHOP": "belongs to another shop", "WRONG_ACCOUNT": "paid to another account"}[code]
        return self._say(code, "HOLD", data, text, result)

    def _speaker_ticket(self, rrn: str) -> str:
        pay = self._payment(rrn)
        if pay is None or not self._one("SELECT 1 FROM commands WHERE rrn=? AND status='ACKED'", rrn):
            raise Conflict("The box has not confirmed this payment")
        case_id = self._case_for("delivery", rrn)["id"]
        self._step(case_id, "SPEAKER")
        care.record(self.conn, self.now(), "SOUNDBOX", f"speaker:{rrn}", kind="speaker",
                    amt=rupees(pay["amount_paise"]), paise=pay["amount_paise"])
        self._update(case_id, state="DONE", code="SPEAKER_REPORTED", verdict="HUMAN", visible=1)
        self._ticket("TECHNICIAN", f"speaker:{config.DEVICE_ID}", case_id, device=config.DEVICE_ID,
                     amt=rupees(pay["amount_paise"]), proof="speaker not audible")
        return case_id

    @atomic
    def report_speaker(self, rrn: str) -> str:
        return self._speaker_ticket(rrn)

    # ------------------------------------------------------------------ images
    @atomic
    def scan_qr(self, vpa: str | None, name: str | None) -> str:
        if not vpa:
            return self._new_case("ask", None, "DONE", "ASK", "QR_UNREADABLE", {})
        mine = self._device()["bound_vpa"]
        if vpa.lower() == mine.lower():
            case_id = self._new_case("ask", None, "DONE", "INFO", "QR_OK", {"vpa": vpa})
            self._step(case_id, "QR_READ", vpa=vpa, mine=mine)
            return case_id
        scan_id = store.new_id("scan")
        self.conn.execute("INSERT INTO scans VALUES (?,?,?,?,NULL)", (scan_id, vpa.lower(), name, self.now()))
        case_id = self._new_case("qr", scan_id, "CONFIRM", "HOLD", "QR_MISMATCH",
                                 {"vpa": vpa.lower(), "scan_id": scan_id, "can_confirm": True})
        self._step(case_id, "QR_READ", vpa=vpa.lower(), mine=mine)
        # Reported at once for Paytm to verify; the siren still needs the shopkeeper's word.
        self._ticket("FRAUD", vpa.lower(), case_id, vpa=vpa.lower(), name=name,
                     proof="standee scan by the shopkeeper (to verify)")
        care.record_qr(self.conn, self.now(), scan_id, kind="scan", vpa=vpa.lower())
        return case_id

    @atomic
    def case_data(self, case_id: str) -> dict[str, Any]:
        row = self._one("SELECT data FROM cases WHERE id=?", case_id)
        return json.loads(row["data"]) if row else {}

    @atomic
    def confirm_fake_qr(self, scan_id: str) -> str:
        now = self.now()
        scan = self._one("SELECT * FROM scans WHERE id=?", scan_id)
        if scan is None:
            raise Conflict("Scan your standee first")
        if scan["confirmed_ts"] is not None:
            raise Conflict("This scan is already confirmed")
        if now - scan["created_ts"] > config.SCAN_TTL:
            raise Conflict("That scan is too old. Scan the standee again")
        if self._one("SELECT 1 FROM scans WHERE confirmed_ts IS NOT NULL AND ?-confirmed_ts < ?",
                     now, config.SIREN_COOLDOWN):
            raise Conflict("An alarm was just sounded. Wait a few seconds")
        self.conn.execute("UPDATE scans SET confirmed_ts=? WHERE id=?", (now, scan_id))
        case = self._case_for("qr", scan_id)
        command = ledger.mint_siren(self.conn, self.key, scan_id, now)
        if command is None:
            raise Conflict("An alarm cannot be raised for this QR")
        self._step(case["id"], "OWNER_OK")
        self._update(case["id"], state="SENT", code="SIREN_SENDING", verdict="HOLD", visible=1,
                     data={"vpa": scan["vpa"], "scan_id": scan_id})
        self._track(case["id"], command, config.ACK_TIMEOUT)
        self._ticket("FRAUD", scan["vpa"], case["id"], vpa=scan["vpa"], name=scan["name"], proof="standee scan")
        care.qr_confirmed(self.conn, scan_id)
        self._step(case["id"], "PUSHED")
        return case["id"]

    @atomic
    def receipt(self, extracted: dict[str, Any] | None) -> str:
        """A customer screenshot is only a hint. The ledger decides, and it never triggers a siren."""
        if not extracted or not (extracted.get("utr") or extracted.get("amount_paise")):
            return self._new_case("ask", None, "DONE", "ASK", "RECEIPT_UNREADABLE", {})
        amount, utr, vpa = extracted.get("amount_paise"), extracted.get("utr"), extracted.get("payee_vpa")
        label = f"Receipt: {rupees(amount) if amount else '?'} to {vpa or 'unknown'}"
        if vpa and vpa != self._device()["bound_vpa"].lower():
            case_id = self._say("WRONG_ACCOUNT", "HOLD", {"vpa": vpa, "suggest_scan": True}, label,
                                "receipt shows a different account")
            self._ticket("FRAUD", vpa, case_id, vpa=vpa, proof="customer receipt (unverified)")
            care.record_qr(self.conn, self.now(), f"receipt:{case_id}", kind="wrong_account", vpa=vpa,
                           amt=rupees(amount) if amount else None, paise=amount or 0)
            return case_id
        return self._answer(rules.Claim(amount, None, utr), label, False)

    # ------------------------------------------------------------------ Paytm ops
    @atomic
    def resolve_ticket(self, ticket_id: str) -> None:
        ticket = self._one("SELECT * FROM tickets WHERE id=?", ticket_id)
        if ticket is None or ticket["status"] != "OPEN":
            raise Conflict("This ticket is already closed")
        self.conn.execute("UPDATE tickets SET status='DONE' WHERE id=?", (ticket_id,))
        store.audit(self.conn, self.now(), "TICKET", ticket_id=ticket_id, action="done")
        if ticket["type"] == "COMPLAINT":
            care.paytm_fixed(self.conn, self.now(), ticket["ref"])
            return
        # The shopkeeper's screen shows what the Paytm team just did.
        case = self._one("SELECT * FROM cases WHERE id=?", json.loads(ticket["data"]).get("case"))
        if case is None:
            return
        self._step(case["id"], {"TECHNICIAN": "TECH_SENT", "BANK": "TEAM_BANK", "FRAUD": "TEAM_FRAUD"}[ticket["type"]])
        technician_coming = ticket["type"] == "TECHNICIAN" and (case["state"] != "DONE" or case["code"] == "SPEAKER_REPORTED")
        if technician_coming:
            self._update(case["id"], code="TECH_SENT", visible=1)
        else:
            self._update(case["id"], visible=1)

    @atomic
    def care_answer(self, complaint_id: str, send: bool) -> None:
        try:
            care.answer(self.conn, self.now(), complaint_id, send, "tap")
        except LookupError as exc:
            raise Conflict(str(exc)) from exc

    # ------------------------------------------------------------------ screen
    @atomic
    def state(self, lang: str = "auto") -> dict[str, Any]:
        device = self._device()
        if lang not in ("hi", "mr"):
            lang = device["lang"]
        attack = json.loads(device["attack"]) if device["attack"] else None
        cases = []
        for row in self.conn.execute("SELECT * FROM cases WHERE visible=1 ORDER BY rev DESC LIMIT 5").fetchall():
            data = json.loads(row["data"])
            steps = [{"id": s["id"], "ts": s["ts"], "code": s["code"],
                      "text": messages.render_step(s["code"], json.loads(s["data"]))}
                     for s in self.conn.execute("SELECT * FROM steps WHERE case_id=? ORDER BY id", (row["id"],))]
            cases.append({"id": row["id"], "state": row["state"], "verdict": row["verdict"], "code": row["code"],
                          "data": data, "steps": steps, **messages.render_case(row["code"], data, lang)})
        tickets = [{**dict(r), "data": json.loads(r["data"])} for r in self.conn.execute(
            "SELECT * FROM tickets ORDER BY (status='OPEN') DESC, created_ts DESC LIMIT 8")]
        false_count = self._one(
            "SELECT COUNT(*) AS c FROM commands c LEFT JOIN payments p ON p.rrn=c.rrn WHERE c.kind='CHIME' AND "
            "c.status='ACKED' AND (p.rrn IS NULL OR p.status<>'SETTLED' OR p.payee_vpa<>?)", config.BOUND_VPA)["c"]
        return {
            "now": self.now(),
            "care": care.view(self.conn, self.now(), lang),
            "box_seen": round(self._box_age(), 1) if device["box_seen"] else None,
            "bank_log": [{"rrn": r["ref"][-4:], "amt": json.loads(r["data"]).get("amt"), "state": r["state"],
                          "batch": json.loads(r["data"]).get("batch"),
                          "days": json.loads(r["data"]).get("days", 0), "code": r["code"],
                          "since": r["created_ts"], "checked": r["updated_ts"]}
                         for r in self.conn.execute("SELECT * FROM cases WHERE kind='bank' ORDER BY created_ts DESC "
                                                    "LIMIT 5")],
            "merchant": {"name": config.MERCHANT_NAME, "vpa": config.BOUND_VPA, "device": config.DEVICE_ID},
            "lang": lang,
            "box_online": device["sim_mode"] != "off" and self._box_age() <= config.BOX_ALIVE,
            "box_mode": device["sim_mode"],
            "box_id": device["box_id"],
            "attack": {"id": attack["id"], "results": attack["results"]} if attack else None,
            "cases": cases,
            "tickets": tickets,
            "stats": {
                "announced": self._one(
                    "SELECT COUNT(*) AS c FROM commands WHERE kind='CHIME' AND status='ACKED'")["c"],
                "false": false_count,
                "watching": self._one(
                    "SELECT COUNT(*) AS c FROM cases WHERE kind='bank' AND state IN ('WATCHING','OVERDUE')")["c"],
                "audit_ok": store.audit_ok(self.conn),
            },
        }

    @atomic
    def attack_samples(self) -> list[dict[str, str]]:
        """Send hostile commands to whichever box is in use. It must refuse every one."""
        now = self.now()
        base = {"cmd": "CHIME", "device_id": config.DEVICE_ID, "jti": store.new_id("atk"), "iat": now,
                "exp": now + 60, "rrn": "999999999999", "amount_paise": 45000}
        raw, sig = ledger.sign(self.key, base)
        out = [{"name": "Amount edited ₹450 → ₹45,000", "payload": raw.replace("45000", "4500000"), "sig": sig}]
        raw, sig = ledger.sign(SigningKey.generate(), base)
        out.append({"name": "Signed with a fraudster's key", "payload": raw, "sig": sig})
        raw, sig = ledger.sign(self.key, {**base, "device_id": "SB_DEL_9999"})
        out.append({"name": "Meant for another shop's box", "payload": raw, "sig": sig})
        raw, sig = ledger.sign(self.key, {**base, "iat": now - 300, "exp": now - 240})
        out.append({"name": "Old command sent late", "payload": raw, "sig": sig})
        last = self._one("SELECT payload,sig FROM commands WHERE kind='CHIME' AND status='ACKED' AND exp_ts>? "
                         "ORDER BY acked_ts DESC LIMIT 1", now)
        if last:
            out.append({"name": "Last real payment replayed", "payload": last["payload"], "sig": last["sig"]})
        self.conn.execute("UPDATE device SET attack=? WHERE id=?", (json.dumps(
            {"id": store.new_id("atk"), "samples": out, "results": None}, ensure_ascii=False), config.DEVICE_ID))
        return out
