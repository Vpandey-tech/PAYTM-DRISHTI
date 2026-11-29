"""Money that never arrived, manual QR reports, a box that is off, and payments stuck at the bank for days."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from nacl.signing import SigningKey

from backend import config
from backend.app import create_app
from backend.engine import Engine
from backend.tests.test_drishti import Box, Clock, run


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def engine(clock):
    return Engine(":memory:", SigningKey.generate(), clock)


def tickets(engine, kind, status="OPEN"):
    return [t for t in engine.state()["tickets"] if t["type"] == kind and t["status"] == status]


def qr_incidents(engine):
    return engine.conn.execute("SELECT COUNT(*) FROM incidents WHERE problem='QR'").fetchone()[0]


def calm(engine, box, clock):
    run(engine, box, clock, config.CARE_QUIET + 2)


# ---------------------------------------------------------------- 1. money that never reached the shop
def test_two_missing_payments_lead_to_one_question_and_a_report(engine, clock):
    box = Box(engine)
    engine.ask("500 aaye, box nahi bola")
    engine.ask("500 aaye, box nahi bola")  # the same customer asking twice counts once
    calm(engine, box, clock)
    assert qr_incidents(engine) == 1 and engine.state()["care"]["ask"] is None
    clock.t += 600
    engine.ask("700 rupaye bheje the")
    calm(engine, box, clock)
    ask = engine.state()["care"]["ask"]
    assert ask["problem"] == "QR" and ask["count"] == 2 and "पैसे आपके खाते में नहीं पहुँचे" in ask["message"]
    engine.care_answer(ask["id"], True)
    report = tickets(engine, "COMPLAINT")[0]["data"]
    assert all("nothing reached the shop" in i["text"] for i in report["incidents"])


def test_a_scan_explains_the_complaint_instead_of_counting_twice(engine, clock):
    engine.ask("500 aaye")
    engine.scan_qr("stranger9981@ybl", None)
    assert qr_incidents(engine) == 1
    text = engine.conn.execute("SELECT data FROM incidents WHERE problem='QR'").fetchone()[0]
    assert "stranger9981@ybl" in text


# ---------------------------------------------------------------- 2. manual scan by the shopkeeper
def test_manual_scan_names_the_account_and_reports_it(engine):
    client = TestClient(create_app(engine, run_loop=False))
    reply = client.post("/api/scan", json={"qr": "upi://pay?pa=stranger9981@ybl&pn=Ramesh%20Store"}).json()
    assert reply["vpa"] == "stranger9981@ybl" and reply["match"] is False and reply["reported"] is True
    fraud = tickets(engine, "FRAUD")
    assert fraud and "to verify" in fraud[0]["data"]["proof"]
    assert engine.conn.execute("SELECT COUNT(*) FROM commands WHERE kind='SIREN'").fetchone()[0] == 0
    ok = client.post("/api/scan", json={"qr": f"upi://pay?pa={config.BOUND_VPA}"}).json()
    assert ok["match"] is True and ok["reported"] is False


# ---------------------------------------------------------------- 3. every payment shows on screen
def test_a_normal_payment_appears_immediately(engine, clock):
    box = Box(engine)
    box.sync()
    engine.customer_pays(45000, "success")
    assert engine.state()["cases"][0]["code"] == "SENDING"
    run(engine, box, clock, 2)
    assert engine.state()["cases"][0]["code"] == "ANNOUNCED"


# ---------------------------------------------------------------- 4. stuck at the bank for days
def test_daily_bank_checks_then_advice_to_contact_the_bank(engine, clock):
    box = Box(engine)
    engine.customer_pays(120000, "pending")
    run(engine, box, clock, config.BANK_TIMEOUT + 1)
    case = engine.state()["cases"][0]
    assert case["code"] == "BANK_OVERDUE"
    for _ in range(config.BANK_REPORT_DAYS):
        clock.t += config.BANK_DAY
        run(engine, box, clock, 1)
    case = next(c for c in engine.state()["cases"] if c["data"].get("days"))
    steps = [s["text"] for s in case["steps"]]
    assert case["code"] == "BANK_STUCK" and "अपने बैंक से बात कीजिए" in case["message"]
    assert sum("Daily check" in s for s in steps) == config.BANK_REPORT_DAYS
    log = engine.state()["bank_log"][0]
    assert log["days"] == config.BANK_REPORT_DAYS and log["amt"] == "₹1,200"
    assert "contact its bank" in tickets(engine, "BANK")[0]["data"]["proof"]
    assert box.played == []  # never announced while unconfirmed


def test_repeated_bank_delays_are_blamed_on_the_bank(engine, clock):
    box = Box(engine)
    for paise in (120000, 130000):
        engine.customer_pays(paise, "pending")
        run(engine, box, clock, config.BANK_TIMEOUT + 2)
        engine.bank_answers(True)
        run(engine, box, clock, 6)
    calm(engine, box, clock)
    ask = engine.state()["care"]["ask"]
    assert ask["problem"] == "BANK" and "पेटीएम की नहीं" in ask["message"]
    assert "bank side" in ask["evidence"]["cause"]


# ---------------------------------------------------------------- 5. box powered off
def test_box_off_waits_for_power_then_calls_a_technician(engine, clock):
    box = Box(engine, "off")
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 12)
    case = engine.state()["cases"][0]
    assert case["code"] == "BOX_OFF" and case["verdict"] == "GIVE" and "चार्जर" in case["message"]
    assert not tickets(engine, "TECHNICIAN")  # first, the shopkeeper checks the plug
    run(engine, box, clock, config.OFFLINE_GRACE)
    case = engine.state()["cases"][0]
    assert case["code"] == "BOX_DEAD" and tickets(engine, "TECHNICIAN")
    assert "announcement(s) waiting" in tickets(engine, "TECHNICIAN")[0]["data"]["proof"]
    box.set("ok")
    run(engine, box, clock, 8)
    assert [p["amount_paise"] for p in box.played] == [45000]  # held, then announced on power-on
    assert not tickets(engine, "TECHNICIAN")


def test_box_back_quickly_needs_no_technician(engine, clock):
    box = Box(engine, "off")
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 12)
    box.set("ok")
    run(engine, box, clock, 8)
    assert len(box.played) == 1 and not tickets(engine, "TECHNICIAN", "OPEN") and not tickets(engine, "TECHNICIAN", "DONE")


# ---------------------------------------------------------------- refinements: digits, bank batch, dispatch
def which_one(engine, box, clock):
    box.sync()
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 2)
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 2)
    return said(engine, "450 aaye")


def said(engine, text):
    case_id = engine.ask(text)[0]
    return next(c for c in engine.state()["cases"] if c["id"] == case_id)


def test_digits_of_an_announced_payment_give_its_time(engine, clock):
    box = Box(engine)
    asked = which_one(engine, box, clock)
    assert asked["code"] == "WHICH_ONE"
    last4 = asked["data"]["options"][0]["last4"]
    reply = said(engine, last4)
    assert reply["code"] == "ALREADY_AT" and "बजे आया था" in reply["message"] and "समय मिलाइए" in reply["message"]
    assert len(box.played) == 2  # nothing announced twice


def test_digits_that_match_nothing_are_named(engine, clock):
    box = Box(engine)
    which_one(engine, box, clock)
    reply = said(engine, "9999")
    assert reply["code"] == "DIGITS_MISMATCH" and "9 9 9 9" in reply["message"] and "…9999" in reply["message_en"]
    money = said(engine, "1200 rupaye aaye")
    assert money["code"] != "DIGITS_MISMATCH"  # an amount right after the question is still an amount


def test_three_stuck_payments_go_to_the_bank_in_one_report(engine, clock):
    box = Box(engine)
    for paise in (120000, 85000, 230000):
        engine.customer_pays(paise, "pending")
    run(engine, box, clock, config.BANK_TIMEOUT + 2)
    bank = tickets(engine, "BANK")
    assert len(bank) == 1 and bank[0]["ref"].startswith("batch:") and bank[0]["data"]["count"] == 3
    summary = engine.state()["cases"][0]
    assert summary["code"] == "BANK_BATCH" and "बैंक रिपोर्ट भेज दी" in summary["message"]
    # reported payments stay quiet: no daily advice, no new alerts
    for _ in range(config.BANK_REPORT_DAYS + 1):
        clock.t += config.BANK_DAY
        run(engine, box, clock, 1)
    assert engine.state()["cases"][0]["code"] == "BANK_BATCH"  # daily checks never pull a reported payment back up
    assert all(r["batch"] for r in engine.state()["bank_log"])
    # a new stuck payment after the report is watched as usual
    engine.customer_pays(64000, "pending")
    run(engine, box, clock, 2)
    assert engine.state()["cases"][0]["code"] == "PENDING"
    # one of the reported payments clears: the report is updated, nothing is announced
    engine.bank_answers(True)
    run(engine, box, clock, 3)
    assert box.played == []
    assert any(p.get("result") == "cleared" for p in tickets(engine, "BANK")[0]["data"]["payments"])


def test_dispatching_a_technician_updates_the_shop_screen(engine, clock):
    box = Box(engine, "off")
    engine.customer_pays(45000, "success")
    run(engine, box, clock, 14 + config.OFFLINE_GRACE)
    engine.resolve_ticket(tickets(engine, "TECHNICIAN")[0]["id"])
    case = engine.state()["cases"][0]
    assert case["code"] == "TECH_SENT" and "तकनीशियन भेज दिया" in case["message"]
    assert "dispatched a technician" in case["steps"][-1]["text"]
    engine.customer_pays(52000, "success")  # still off: no second technician for the same outage
    run(engine, box, clock, 14 + config.OFFLINE_GRACE)
    assert not tickets(engine, "TECHNICIAN")
    box.set("ok")
    run(engine, box, clock, 10)
    assert len(box.played) == 2



def test_late_payments_are_announced_once_then_only_the_batch(engine, clock):
    box = Box(engine)
    heard = []
    def top():
        c = engine.state()["cases"][0]
        if not heard or heard[-1] != (c["id"], c["code"]):
            heard.append((c["id"], c["code"]))
    for paise in (120000, 85000, 230000):
        engine.customer_pays(paise, "pending")
        run(engine, box, clock, 5)
        top()
    for _ in range(int(config.BANK_TIMEOUT)):
        run(engine, box, clock, 1)
        top()
    for _ in range(config.BANK_REPORT_DAYS + 2):
        clock.t += config.BANK_DAY
        run(engine, box, clock, 1)
        top()
    after_pending = [code for _, code in heard if code != "PENDING"]
    assert after_pending == ["BANK_OVERDUE", "BANK_BATCH"]  # one "late", one report, then silence


def test_a_single_late_payment_is_not_repeated_every_day(engine, clock):
    box = Box(engine)
    engine.customer_pays(120000, "pending")
    run(engine, box, clock, config.BANK_TIMEOUT + 1)
    revs = []
    for _ in range(config.BANK_REPORT_DAYS - 1):
        clock.t += config.BANK_DAY
        run(engine, box, clock, 1)
        revs.append(engine.conn.execute("SELECT rev FROM cases WHERE kind='bank'").fetchone()[0])
    assert len(set(revs)) == 1  # logged daily, but not pushed to the front again
