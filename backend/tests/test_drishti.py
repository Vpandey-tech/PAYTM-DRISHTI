"""Behaviour tests with a fake clock and a fake Soundbox. No network, no sleeping."""
from __future__ import annotations

import json
import random
import re

import pytest
from fastapi.testclient import TestClient
from nacl.signing import SigningKey

from backend import ai, config, language, ledger, messages, store
from backend.app import create_app, parse_qr
from backend.engine import Conflict, Engine


class Clock:
    def __init__(self) -> None:
        self.t = 1_800_000_000.0

    def __call__(self) -> float:
        return self.t


class Box:
    """Mimics the browser Soundbox: verifies, de-duplicates and confirms commands."""

    def __init__(self, engine: Engine, mode: str = "ok") -> None:
        self.e, self.pending = engine, []
        self.played: list[dict] = []
        self.seen: set[str] = set()
        if mode != "ok":
            self.set(mode)

    def set(self, mode: str) -> None:
        self.e.set_box_mode(mode)

    def sync(self) -> None:
        reply = self.e.box_sync("box-1", False, self.pending)
        self.pending = []
        for c in reply["commands"]:
            self.e.key.verify_key.verify(c["payload"].encode(), bytes.fromhex(c["sig"]))
            p = json.loads(c["payload"])
            key = p.get("rrn") or p["jti"]
            if key not in self.seen:
                self.seen.add(key)
                self.played.append(p)
            self.pending.append({"id": c["id"], "jti": p["jti"], "ok": True})


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def engine(clock):
    return Engine(":memory:", SigningKey.generate(), clock)


def run(engine: Engine, box: Box, clock: Clock, seconds: float, step: float = 0.5) -> None:
    for _ in range(int(seconds / step)):
        box.sync()
        engine.tick()
        clock.t += step


def top(engine: Engine) -> dict:
    return engine.state()["cases"][0]


def case(engine: Engine, case_id: str) -> dict:
    return next(c for c in engine.state()["cases"] if c["id"] == case_id)


def ask(engine: Engine, text: str) -> dict:
    return case(engine, engine.ask(text)[0])


def tickets(engine: Engine, kind: str, status: str = "OPEN") -> list[dict]:
    return [t for t in engine.state()["tickets"] if t["type"] == kind and t["status"] == status]


# ---------------------------------------------------------------- understanding speech
@pytest.mark.parametrize("text,amounts", [
    ("450 aaye box chup hai", [45000]),
    ("Bhaiya ₹450 aaye par soundbox nahi bola", [45000]),
    ("४५० रुपये आले", [45000]),
    ("साडेचारशे रुपये आले, बॉक्स बोलला नाही", [45000]),
    ("साडे चारशे आले", [45000]),
    ("saade chaar sau aaye", [45000]),
    ("saadechaarshe aale", [45000]),
    ("चारशे पन्नास आले", [45000]),
    ("char sau pachas rupaye", [45000]),
    ("साढ़े चार सौ", [45000]),
    ("dedh sau", [15000]),
    ("dedh hazar bheja", [150000]),
    ("dhai sau", [25000]),
    ("paune paanch sau", [47500]),
    ("ek hazar do sau", [120000]),
    ("barah sau ka payment", [120000]),
    ("saade teen hazar", [350000]),
    ("2 hazar diye", [200000]),
    ("18,500 aaye hain", [1850000]),
    ("1,00,000 rupees", [10000000]),
    ("rs 450.50", [45050]),
    ("das rupaye", [1000]),
    ("SB 1042 box band hai, 450 aaya", [45000]),
    ("kal 2 baar bola, 450 aaya", [45000]),
    ("3 baje 450 aaya", [45000]),
    ("mera number 9876543210 hai, 450 aaya", [45000]),
    ("ek customer ne 450 diya", [45000]),
    ("she paid 450", [45000]),
    ("450 aaya, aur 1200 ka screenshot", [45000, 120000]),
    ("four hundred fifty rupees", [45000]),
    ("one customer paid four hundred and fifty", [45000]),
    ("payment 450 at 10:30", [45000]),
    ("10:30 baje 450 aaya", [45000]),
    ("aaj 29 tarikh ko 450 aaya", [45000]),
    ("mene 2 samosa diye 30 rupaye aaye", [3000]),
    ("\u0938\u093e\u095d\u0947 \u091a\u093e\u0930 \u0938\u094c", [45000]),  # precomposed letter
    ("\u0938\u093e\u0922\u093c\u0947 \u091a\u093e\u0930 \u0938\u094c", [45000]),  # letter plus dot
    ("4\u200b50 aaya", [45000]),
    ("do sau pachas", [25000]),
    ("Rs.450 aaya", [45000]),
    ("paisa aaya kya? box nahi bola", [None]),
    ("", [None]),
    ("-450", [None]),
    ("0", [None]),
    ("99999999999999999999", [None]),
])
def test_amounts(text, amounts):
    assert [c.amount_paise for c in language.parse(text)] == amounts


def test_reference_numbers():
    assert language.parse("450 aaya utr last 4 9999")[0].last4 == "9999"
    assert language.parse("500 aaye, aakhri chaar 7741")[0].last4 == "7741"
    claim = language.parse("UTR 4332 1045 0001 ka 450")[0]
    assert (claim.utr, claim.amount_paise) == ("433210450001", 45000)
    assert language.digits_only_reply("7 7 4 1") == "7741"
    assert language.digits_only_reply("saat saat char ek") == "7741"
    assert language.digits_only_reply("450 aaye") is None


# ---------------------------------------------------------------- scenario 1: silent box
def test_healthy_box_needs_no_intervention(engine, clock):
    box = Box(engine)
    box.sync()
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 8)
    assert [p["amount_paise"] for p in box.played] == [45000]
    shown = engine.state()["cases"]
    assert [c["code"] for c in shown] == ["ANNOUNCED"] and engine.state()["stats"]["announced"] == 1
    assert "RESET" not in [s["code"] for s in shown[0]["steps"]]  # shown on screen, but no repair was needed


def test_stuck_box_is_repaired_without_being_asked(engine, clock):
    box = Box(engine)
    box.sync()
    box.set("stale")
    # Hold the reset back long enough for silence to be noticed.
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 12)
    c = top(engine)
    assert c["code"] == "ANNOUNCED" and c["verdict"] == "GIVE"
    assert {"NO_ACK", "BOX_ALIVE", "RESET", "RESET_OK", "RESENT", "CONFIRMED"} <= {s["code"] for s in c["steps"]}
    assert len(box.played) == 1 and engine.state()["stats"]["announced"] == 1


def test_dead_box_goes_to_a_human_and_recovers_once(engine, clock):
    box = Box(engine, "off")
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 14 + config.OFFLINE_GRACE)
    c = top(engine)
    assert c["code"] == "BOX_DEAD" and c["verdict"] == "HUMAN" and tickets(engine, "TECHNICIAN")
    box.set("ok")
    run(engine, box, clock, 6)
    assert top(engine)["code"] == "ANNOUNCED" and len(box.played) == 1
    assert not tickets(engine, "TECHNICIAN")


def test_box_returning_after_15_minutes_stays_silent(engine, clock):
    box = Box(engine, "off")
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 14)
    clock.t += config.FRESH_WINDOW
    box.set("ok")
    run(engine, box, clock, 10)
    assert box.played == [] and top(engine)["code"] == "BOX_BACK_LATE"  # reported, never announced as new


def test_a_failed_retry_does_not_loop(engine, clock):
    box = Box(engine, "off")
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 14)
    box.set("ok")
    for _ in range(40):  # heartbeats resume but nothing is ever confirmed
        engine.box_sync("box-1", False, [])
        engine.tick()
        clock.t += 0.5
    assert top(engine)["code"] == "BOX_DEAD" and len(tickets(engine, "TECHNICIAN")) == 1


def test_confirmation_cannot_be_undone_and_never_chimes_twice(engine, clock):
    box = Box(engine)
    box.sync()
    rrn = engine.customer_pays(45000, "success")["rrn"]
    box.sync()
    ack = box.pending[0]
    run(engine, box, clock, 2)
    engine.box_sync("box-1", False, [{**ack, "ok": False, "code": "REPLAY"}])
    assert engine.conn.execute("SELECT status FROM commands").fetchone()["status"] == "ACKED"
    assert ask(engine, "450 aaye")["code"] == "ALREADY"
    run(engine, box, clock, 10)
    assert len(box.played) == 1
    assert ledger.mint_chime(engine.conn, engine.key, rrn, clock.t) is None


def test_forged_or_mismatched_confirmation_is_ignored(engine):
    engine.box_sync("box-1", True, [])
    engine.customer_pays(45000, "success")
    reply = engine.box_sync("box-1", False, [])
    command = reply["commands"][0]
    engine.box_sync("box-1", False, [{"id": command["id"], "jti": "guessed", "ok": True}])
    assert engine.state()["stats"]["announced"] == 0


def test_second_browser_tab_cannot_receive_commands(engine, clock):
    engine.box_sync("box-1", True, [])
    engine.customer_pays(45000, "success")
    other = engine.box_sync("box-2", False, [])
    assert other["active"] is False and other["commands"] == []
    assert engine.box_sync("box-2", True, [])["active"] is True
    assert engine.box_sync("box-1", False, [])["active"] is False


def test_speaker_not_heard_opens_technician(engine, clock):
    box = Box(engine)
    box.sync()
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 3)
    c = ask(engine, "450 aaya, speaker kharab hai")
    assert c["code"] == "SPEAKER_REPORTED" and tickets(engine, "TECHNICIAN") and len(box.played) == 1


def test_idle_tab_cannot_take_over_a_powered_off_box(engine, clock):
    engine.box_sync("box-1", True, [])
    clock.t += 600
    assert engine.box_sync("box-2", False, [])["active"] is False
    assert engine.box_sync("box-1", False, [])["active"] is True


def test_box_with_an_old_key_gets_nothing(engine):
    engine.customer_pays(45000, "success")
    reply = engine.box_sync("box-old", True, [], "0" * 64)
    assert reply["rekey"] and not reply["active"] and reply["commands"] == []
    good = bytes(engine.key.verify_key).hex()
    assert engine.box_sync("box-new", True, [], good)["commands"]


# ---------------------------------------------------------------- claim safety
def test_old_unannounced_payment_is_never_announced_as_new(engine, clock):
    c = ask(engine, "777 aaye box chup hai")
    assert c["code"] == "STALE" and c["verdict"] == "HOLD"
    assert engine.conn.execute("SELECT COUNT(*) FROM commands").fetchone()[0] == 0


def test_wrong_digits_are_refused(engine, clock):
    engine.customer_pays(45000, "success")
    assert ask(engine, "450 aaya utr last 4 0000")["code"] == "DIGITS_MISMATCH"


def test_lying_customer_after_a_real_payment_is_flagged(engine, clock):
    box = Box(engine)
    box.sync()
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 30)
    c = ask(engine, "450 aaye")
    assert c["code"] == "ALREADY" and c["verdict"] == "CHECK" and c["data"]["suggest_scan"]
    assert len(box.played) == 1


def test_fake_qr_payment_has_no_ledger_row(engine):
    assert engine.customer_pays(45000, "fake_qr") == {"recorded": False}
    c = ask(engine, "450 aaye, box nahi bola")
    assert c["code"] == "NOT_FOUND" and c["verdict"] == "HOLD" and c["data"]["suggest_scan"]


def test_two_same_amounts_ask_then_continue_by_voice(engine, clock):
    box = Box(engine, "off")
    first = engine.customer_pays(50000, "success")["rrn"]
    engine.customer_pays(50000, "success")
    c = ask(engine, "500 aaye")
    assert c["code"] == "WHICH_ONE" and len(c["data"]["options"]) == 2
    answer = case(engine, engine.ask(" ".join(first[-4:]))[0])
    assert answer["data"]["rrn"] == first and answer["verdict"] == "GIVE" and box.played == []


def test_missing_amount_asks(engine):
    assert ask(engine, "paisa aaya kya")["code"] == "NEED_AMOUNT"


def test_answer_still_works_after_another_event(engine, clock):
    first = engine.customer_pays(50000, "success")["rrn"]
    engine.customer_pays(50000, "success")
    engine.ask("500 aaye")
    engine.customer_pays(120000, "pending")  # something else happens before the reply
    assert case(engine, engine.ask(first[-4:])[0])["data"]["rrn"] == first


def test_a_new_amount_is_not_mistaken_for_digits(engine, clock):
    engine.customer_pays(50000, "success")
    engine.customer_pays(50000, "success")
    engine.customer_pays(120000, "success")
    engine.ask("500 aaye")
    assert case(engine, engine.ask("1200")[0])["data"]["amt"] == "\u20b91,200"


def test_many_silent_payments_make_one_technician_visit(engine, clock):
    box = Box(engine, "off")
    for _ in range(3):
        engine.customer_pays(45000, "success")
    run(engine, box, clock, 16 + config.OFFLINE_GRACE)
    assert len(tickets(engine, "TECHNICIAN")) == 1
    box.set("ok")
    run(engine, box, clock, 6)
    assert len(box.played) == 3 and not tickets(engine, "TECHNICIAN")


def test_speaker_fault_stays_open_after_later_playback(engine, clock):
    box = Box(engine)
    box.sync()
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 3)
    engine.ask("450 aaya speaker kharab hai")
    engine.customer_pays(120000, "success")
    run(engine, box, clock, 3)
    assert tickets(engine, "TECHNICIAN")


# ---------------------------------------------------------------- scenario 2: bank pending
def test_pending_is_watched_and_announced_without_being_asked(engine, clock):
    box = Box(engine)
    box.sync()
    engine.customer_pays(120000, "pending")
    run(engine, box, clock, 20)
    assert box.played == [] and top(engine)["verdict"] == "WAIT"
    assert ask(engine, "1200 aaye")["code"] == "PENDING"
    engine.bank_answers(True)
    run(engine, box, clock, 4)
    assert [p["amount_paise"] for p in box.played] == [120000] and top(engine)["code"] == "ANNOUNCED"


def test_pending_that_fails_is_never_announced(engine, clock):
    box = Box(engine)
    engine.customer_pays(120000, "pending")
    engine.bank_answers(False)
    run(engine, box, clock, 6)
    assert box.played == [] and top(engine)["code"] == "FAILED"
    assert ask(engine, "1200 aaye")["code"] == "FAILED"


def test_bank_timeout_goes_to_human_then_still_resolves(engine, clock):
    box = Box(engine)
    engine.customer_pays(120000, "pending")
    run(engine, box, clock, config.BANK_TIMEOUT + 2)
    assert top(engine)["code"] == "BANK_OVERDUE" and tickets(engine, "BANK") and box.played == []
    engine.bank_answers(True)
    run(engine, box, clock, 4)
    assert len(box.played) == 1 and not tickets(engine, "BANK")


def test_watcher_survives_restart(tmp_path, clock):
    key, path = SigningKey.generate(), str(tmp_path / "d.db")
    first = Engine(path, key, clock)
    first.customer_pays(120000, "pending")
    first.bank_answers(True)
    first.conn.close()
    second = Engine(path, key, clock)
    box = Box(second)
    run(second, box, clock, 4)
    assert len(box.played) == 1


# ---------------------------------------------------------------- the team queue
def test_closing_a_ticket_announces_nothing(engine, clock):
    box = Box(engine, "off")
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 14 + config.OFFLINE_GRACE)
    ticket = tickets(engine, "TECHNICIAN")[0]["id"]
    engine.resolve_ticket(ticket)
    with pytest.raises(Conflict):
        engine.resolve_ticket(ticket)
    assert box.played == [] and not tickets(engine, "TECHNICIAN")


def test_old_database_with_risk_rows_starts_fresh(tmp_path, clock):
    path = str(tmp_path / "old.db")
    conn = store.sqlite3.connect(path)
    conn.execute("CREATE TABLE payments (rrn TEXT, status TEXT CHECK (status IN ('SETTLED','RISK_HOLD')))")
    conn.execute("INSERT INTO payments VALUES ('1','RISK_HOLD')")
    conn.commit()
    conn.close()
    engine = Engine(path, SigningKey.generate(), clock)
    assert [r["status"] for r in engine.conn.execute("SELECT status FROM payments")] == ["SETTLED"]


# ---------------------------------------------------------------- scenario 3: fake QR
def test_siren_needs_a_real_mismatching_scan(engine, clock):
    with pytest.raises(Conflict):
        engine.confirm_fake_qr("scan_invented")
    ok = case(engine, engine.scan_qr(config.BOUND_VPA.upper(), None))
    assert ok["code"] == "QR_OK" and "scan_id" not in ok["data"]
    assert engine.conn.execute("SELECT COUNT(*) FROM commands").fetchone()[0] == 0


def test_fake_qr_siren_once_with_rate_limit(engine, clock):
    box = Box(engine)
    box.sync()
    bad = case(engine, engine.scan_qr("stranger9981@ybl", "Ramesh Kirana"))
    run(engine, box, clock, 2)
    assert box.played == [] and bad["data"]["can_confirm"]
    engine.confirm_fake_qr(bad["data"]["scan_id"])
    run(engine, box, clock, 4)
    assert [p["cmd"] for p in box.played] == ["SIREN"] and top(engine)["code"] == "SIREN_ON"
    with pytest.raises(Conflict):
        engine.confirm_fake_qr(bad["data"]["scan_id"])
    other = case(engine, engine.scan_qr("other@ybl", None))
    with pytest.raises(Conflict):
        engine.confirm_fake_qr(other["data"]["scan_id"])


def test_old_scan_cannot_sound_the_siren(engine, clock):
    bad = case(engine, engine.scan_qr("stranger9981@ybl", None))
    clock.t += config.SCAN_TTL + 1
    with pytest.raises(Conflict):
        engine.confirm_fake_qr(bad["data"]["scan_id"])


def test_siren_on_dead_box_is_escalated(engine, clock):
    box = Box(engine, "off")
    bad = case(engine, engine.scan_qr("stranger9981@ybl", None))
    engine.confirm_fake_qr(bad["data"]["scan_id"])
    run(engine, box, clock, 14)
    assert top(engine)["code"] == "SIREN_FAILED" and tickets(engine, "TECHNICIAN") and tickets(engine, "FRAUD")


# ---------------------------------------------------------------- receipts
def test_unreadable_receipt_accuses_nobody(engine):
    c = case(engine, engine.receipt(None))
    assert c["code"] == "RECEIPT_UNREADABLE" and not engine.state()["tickets"]


def test_receipt_checks(engine, clock):
    rrn = engine.customer_pays(45000, "success")["rrn"]
    wrong = case(engine, engine.receipt({"amount_paise": 45000, "payee_vpa": "stranger9981@ybl", "utr": None}))
    assert wrong["code"] == "WRONG_ACCOUNT" and tickets(engine, "FRAUD")
    edited = case(engine, engine.receipt({"amount_paise": 4500000, "utr": rrn, "payee_vpa": None}))
    assert edited["code"] == "AMOUNT_MISMATCH"
    missing = case(engine, engine.receipt({"amount_paise": 45000, "utr": "123412341234", "payee_vpa": None}))
    assert missing["code"] == "NOT_FOUND"
    assert engine.conn.execute("SELECT COUNT(*) FROM commands WHERE kind='SIREN'").fetchone()[0] == 0


def test_receipt_cleaner():
    assert ai.clean_receipt({"readable": False, "amount_paise": 45000}) is None
    assert ai.clean_receipt({"readable": True, "amount_paise": 4.5, "utr": "abc", "payee_vpa": "x; drop"}) is None
    assert ai.clean_receipt("junk") is None


# ---------------------------------------------------------------- signing, storage, API
def test_minting_refuses_everything_unsafe(engine, clock):
    now = clock.t
    rows = [("222222222201", config.MERCHANT_ID, 100, "stranger@ybl", "SETTLED", now),
            ("222222222202", "M_OTHER", 100, config.BOUND_VPA, "SETTLED", now),
            ("222222222203", config.MERCHANT_ID, 0, config.BOUND_VPA, "SETTLED", now),
            ("222222222204", config.MERCHANT_ID, 100, config.BOUND_VPA, "SETTLED", None),
            ("222222222205", config.MERCHANT_ID, 100, config.BOUND_VPA, "DEEMED_APPROVED", now),
            ("222222222206", config.MERCHANT_ID, 100, config.BOUND_VPA, "SETTLED", now - config.FRESH_WINDOW - 1),
            ("222222222207", config.MERCHANT_ID, 4.5, config.BOUND_VPA, "SETTLED", now)]
    for rrn, merchant, amount, payee, status, settled in rows:
        engine.conn.execute("INSERT INTO payments VALUES (?,?,?,'a@b',?,?,?,?,?)",
                            (rrn, merchant, amount, payee, status, status, now, settled))
        assert ledger.mint_chime(engine.conn, engine.key, rrn, now) is None, rrn


def test_audit_chain_detects_tampering(engine):
    engine.customer_pays(45000, "success")
    assert store.audit_ok(engine.conn)
    engine.conn.execute("UPDATE audit SET data='{}' WHERE seq=2")
    assert not store.audit_ok(engine.conn)


def test_random_actions_never_break_the_money_rules(engine, clock):
    rng = random.Random(7)
    box = Box(engine)
    for _ in range(1500):
        action = rng.randrange(10)
        try:
            if action == 0:
                engine.customer_pays(rng.choice([45000, 50000, 120000]), rng.choice(["success", "pending"]))
            elif action == 1:
                engine.bank_answers(rng.random() < 0.6)
            elif action == 2:
                box.set(rng.choice(["ok", "stale", "off"]))
            elif action == 3:
                engine.ask(rng.choice(["450 aaye", "500 aaye", "1200 aaye speaker kharab", "777 aaye"]))
            elif action == 4 and engine.state()["tickets"]:
                t = rng.choice(engine.state()["tickets"])
                engine.resolve_ticket(t["id"])
        except Conflict:
            pass
        run(engine, box, clock, rng.choice([0.5, 2, 5]))
        if rng.random() < 0.01:
            clock.t += 1000
    played = [p["rrn"] for p in box.played]
    assert played and len(played) == len(set(played)), "a payment was announced twice"
    for p in box.played:
        row = engine.conn.execute("SELECT * FROM payments WHERE rrn=?", (p["rrn"],)).fetchone()
        assert row["status"] == "SETTLED" and row["amount_paise"] == p["amount_paise"]
    stats = engine.state()["stats"]
    assert stats["false"] == 0 and stats["audit_ok"]


@pytest.mark.parametrize("qr,vpa", [
    ("upi://pay?pa=ramesh@paytm&pn=R", "ramesh@paytm"),
    ("UPI://PAY?pa=Ramesh%40Paytm", "ramesh@paytm"),
    ("upi://pay?pa=ramesh@paytm&pa=stranger@ybl", None),
    ("upi://pay?pn=x", None),
    ("https://evil.example/?pa=ramesh@paytm", None),
    ("hello ramesh@paytm", None),
    ("upi://pay?pa=a@b@c", None),
])
def test_qr_parsing(qr, vpa):
    assert parse_qr(qr)[0] == vpa


def test_http_guards(engine):
    client = TestClient(create_app(engine, run_loop=False))
    assert client.get("/api/state").status_code == 200
    assert client.post("/api/sim/reset", content="x", headers={"content-type": "text/plain"}).status_code == 415
    assert client.get("/api/state", headers={"host": "evil.example"}).status_code == 400
    assert client.post("/api/scan/confirm", json={"scan_id": "nope"}).status_code == 409
    assert client.post("/api/sim/pay", json={"amount_paise": -1}).status_code == 422
    assert client.post("/api/ask", json={"text": ""}).status_code == 422
    secret = bytes(engine.key).hex()
    assert secret not in client.get("/api/box/config").text + client.get("/api/state").text
    for lang in ("auto", "hi", "mr"):
        engine.ask("450 aaye")
        assert client.get(f"/api/state?lang={lang}").json()["cases"][0]["message"]


# ---------------------------------------------------------------- speech and language
@pytest.mark.parametrize("text,lang", [
    ("450 aaye box chup hai", "hi"), ("₹450 आए पर बॉक्स नहीं बोला", "hi"), ("पाँच सौ रुपये आए हैं", "hi"),
    ("₹450 आले, box बोलला नाही", "mr"), ("साडेचारशे रुपये आले", "mr"), ("450 aale ka", "mr"),
    ("did 450 come", "hi"),
])
def test_language_detection(text, lang):
    assert language.detect(text) == lang


def test_reply_language_follows_the_shopkeeper(engine):
    assert engine.state()["lang"] == "hi"
    engine.ask("450 आले, बॉक्स बोलला नाही")
    assert engine.state()["lang"] == "mr" and "आले" in engine.state()["cases"][0]["message"]
    engine.ask("450")  # nothing to detect: keep the current language
    assert engine.state()["lang"] == "mr"
    engine.ask("450 रुपये आए हैं")
    assert engine.state()["lang"] == "hi"
    engine.ask("what happened", "mr-IN")
    assert engine.state()["lang"] == "mr"


def test_nothing_spoken_contains_english_or_account_names():
    data = {"amt": "₹18,500", "claimed": "₹450.50", "count": 2, "payer": "arj***@okaxis", "vpa": "x@ybl", "time": "10:00"}
    for code in messages.CASES:
        for lang in ("hi", "mr"):
            spoken = messages.render_case(code, data, lang)["message"]
            assert not re.search(r"[A-Za-z@*₹{}]", spoken), (code, lang, spoken)
            assert len(spoken) < 110, (code, lang)


@pytest.mark.parametrize("text,expected", [
    ("haan alarm bajao", True), ("हाँ अलार्म बजाओ", True), ("अलार्म बजाओ", True), ("होय अलार्म वाजवा", True),
    ("siren chalu karo", True), ("haan", False), ("alarm mat bajao", False), ("अलार्म नहीं बजाना", False),
    ("alarm kyu baja", True), ("450 aaye", False),
])
def test_spoken_alarm_order(text, expected):
    assert language.confirms_alarm(text) is expected


def test_voice_can_confirm_only_a_waiting_scan(engine, clock):
    assert engine.ask("alarm bajao") == [] and not engine.state()["cases"]  # nothing waiting: no alarm, no question
    engine.scan_qr("stranger9981@ybl", None)
    engine.ask("haan")
    sirens = "SELECT COUNT(*) FROM commands WHERE kind='SIREN'"
    assert engine.conn.execute(sirens).fetchone()[0] == 0  # reported to Paytm at once, but no siren on a bare "haan"
    engine.ask("हाँ, अलार्म बजाओ")
    assert tickets(engine, "FRAUD") and engine.conn.execute("SELECT COUNT(*) FROM commands WHERE kind='SIREN'").fetchone()[0] == 1


def test_hands_free_ignores_shop_chatter():
    for chatter in ("chai pi lo", "कल मिलते हैं", "bhaiya namaste"):
        assert not language.is_payment_talk(chatter), chatter
    for payment in ("450 aaye", "पैसे आए क्या", "box nahi bola", "पाँच सौ"):
        assert language.is_payment_talk(payment), payment


def test_voice_endpoint(engine, monkeypatch):
    client = TestClient(create_app(engine, run_loop=False))
    send = lambda hands_free: client.post("/api/voice", json={"audio_base64": "AAAA", "hands_free": hands_free}).json()
    monkeypatch.setattr(ai, "transcribe", lambda *_: ("कल मिलते हैं", "hi-IN"))
    assert send(True)["ignored"] and send(True)["cases"] == []
    monkeypatch.setattr(ai, "transcribe", lambda *_: ("450 आले", "mr-IN"))
    assert send(True)["cases"] and engine.state()["lang"] == "mr"
    monkeypatch.setattr(ai, "transcribe", lambda *_: (None, None))
    assert send(False)["cases"] == []


def test_attack_check_runs_on_the_box_in_use(engine):
    engine.box_sync("box-1", True, [])
    engine.attack_samples()
    attack = engine.box_sync("box-1", False, [])["attack"]
    results = [{"name": s["name"], "blocked": True, "code": "X"} for s in attack["samples"]]
    engine.box_sync("box-1", False, [], None, {"id": attack["id"], "results": results})
    assert engine.state()["attack"]["results"] == results
    assert engine.box_sync("box-1", False, [])["attack"] is None


def test_phone_access_needs_the_pairing_key(engine):
    phone = {"host": "10.0.0.5", "key": "secret-pair-key", "url": "https://10.0.0.5:8443/?view=phone&key=secret-pair-key"}
    app = create_app(engine, run_loop=False, phone=phone)
    outside = TestClient(app, base_url="https://10.0.0.5", client=("10.0.0.9", 5000))
    assert outside.get("/api/state").status_code == 403
    assert outside.get("/api/state?key=wrong").status_code == 403
    assert outside.get("/api/state?key=secret-pair-key").status_code == 200
    assert outside.get("/api/state").status_code == 200  # the cookie now identifies the phone
    for path, body in (("/api/sim/pay", {"amount_paise": 100}), ("/api/tickets/x", {"action": "done"})):
        assert outside.post(path, json=body).status_code == 403
    assert outside.get("/api/phone").status_code == 403
    assert TestClient(app).get("/api/phone").json()["url"] == phone["url"]
    unpaired = TestClient(create_app(engine, run_loop=False), base_url="https://testserver", client=("10.0.0.9", 1))
    assert unpaired.get("/api/state?key=").status_code == 403


def test_old_database_is_upgraded(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE device (id TEXT PRIMARY KEY, merchant_id TEXT NOT NULL, merchant_name TEXT NOT NULL, "
                "bound_vpa TEXT NOT NULL, box_id TEXT, box_seen REAL NOT NULL DEFAULT 0, "
                "reset_wanted INTEGER NOT NULL DEFAULT 0, reset_done INTEGER NOT NULL DEFAULT 0)")
    old.commit(); old.close()
    upgraded = Engine(path, SigningKey.generate())
    assert upgraded.state()["lang"] == "hi"
    upgraded.conn.close()
