"""The care agent: repeated problems become one polite question, and a complaint only after a yes."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from nacl.signing import SigningKey

from backend import care, config, language
from backend.app import create_app
from backend.engine import Conflict, Engine
from backend.tests.test_drishti import Box, Clock, run


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def engine(clock):
    return Engine(":memory:", SigningKey.generate(), clock)


def silent_sale(engine, box, clock, paise=45000):
    """The box is stuck when a payment arrives; Drishti repairs it and the payment is announced."""
    box.set("stale")
    engine.customer_pays(paise, "success")
    run(engine, box, clock, 14)


def view(engine):
    return engine.state()["care"]


def complaints(engine, status="OPEN"):
    return [t for t in engine.state()["tickets"] if t["type"] == "COMPLAINT" and t["status"] == status]


def calm(engine, box, clock):
    run(engine, box, clock, config.CARE_QUIET + 2)


# ---------------------------------------------------------------- asking
def test_three_silences_lead_to_one_question_then_a_complaint(engine, clock):
    box = Box(engine)
    for paise in (45000, 52000, 61000):
        silent_sale(engine, box, clock, paise)
    assert len(box.played) == 3
    calm(engine, box, clock)
    ask = view(engine)["ask"]
    assert ask and ask["problem"] == "SOUNDBOX" and ask["count"] == 3
    assert "3 बार" in ask["message"] and "भेजो" in ask["message"]
    assert not complaints(engine)  # nothing is sent before the shopkeeper says yes

    engine.care_answer(ask["id"], True)
    ticket = complaints(engine)[0]["data"]
    assert ticket["count"] == 3 and len(ticket["incidents"]) == 3
    assert "stuck" in ticket["cause"] and ticket["consent"].startswith("Shopkeeper approved by tap")
    assert all("fixed by Drishti" in i["text"] for i in ticket["incidents"])
    assert ticket["impact"] == "₹1,580 across 3 payments"
    assert view(engine)["ask"] is None and view(engine)["update"]["code"] == "FILED"


def test_below_the_threshold_nobody_is_asked(engine, clock):
    box = Box(engine)
    silent_sale(engine, box, clock)
    silent_sale(engine, box, clock, 52000)
    calm(engine, box, clock)
    assert view(engine)["ask"] is None
    assert next(w for w in view(engine)["watch"] if w["problem"] == "SOUNDBOX")["count"] == 2


def test_never_asks_while_a_customer_is_being_served(engine, clock):
    box = Box(engine)
    for paise in (45000, 52000):
        silent_sale(engine, box, clock, paise)
    box.set("stale")
    engine.customer_pays(61000, "success")
    for _ in range(40):  # through the whole repair, the question must wait
        run(engine, box, clock, 0.5)
        assert view(engine)["ask"] is None
        if engine.state()["stats"]["announced"] == 3:
            break
    assert len(box.played) == 3 and view(engine)["ask"] is None
    calm(engine, box, clock)
    assert view(engine)["ask"] is not None


def test_later_is_respected_until_snooze_ends_and_new_evidence_arrives(engine, clock):
    box = Box(engine)
    for paise in (45000, 52000, 61000):
        silent_sale(engine, box, clock, paise)
    calm(engine, box, clock)
    engine.care_answer(view(engine)["ask"]["id"], False)
    clock.t += config.CARE_SNOOZE
    calm(engine, box, clock)
    assert view(engine)["ask"] is None  # snooze over, but nothing new since "later"
    silent_sale(engine, box, clock, 70000)
    calm(engine, box, clock)
    assert view(engine)["ask"]["count"] == 4  # new evidence after the snooze: one new question


def test_snooze_holds_even_when_problems_continue(engine, clock):
    box = Box(engine)
    for paise in (45000, 52000, 61000):
        silent_sale(engine, box, clock, paise)
    calm(engine, box, clock)
    engine.care_answer(view(engine)["ask"]["id"], False)
    for paise in (70000, 80000):
        silent_sale(engine, box, clock, paise)
    calm(engine, box, clock)
    assert view(engine)["ask"] is None and not complaints(engine)


def test_silence_is_never_consent(engine, clock):
    box = Box(engine)
    for paise in (45000, 52000, 61000):
        silent_sale(engine, box, clock, paise)
    calm(engine, box, clock)
    assert view(engine)["ask"]
    clock.t += config.CARE_ASK_TTL + 1
    run(engine, box, clock, 1)
    assert view(engine)["ask"] is None and not complaints(engine)


def test_new_incidents_join_the_filed_complaint_without_asking(engine, clock):
    box = Box(engine)
    for paise in (45000, 52000, 61000):
        silent_sale(engine, box, clock, paise)
    calm(engine, box, clock)
    engine.care_answer(view(engine)["ask"]["id"], True)
    for paise in (70000, 80000, 90000):
        silent_sale(engine, box, clock, paise)
    calm(engine, box, clock)
    assert view(engine)["ask"] is None
    assert len(complaints(engine)) == 1 and complaints(engine)[0]["data"]["count"] == 6


def test_paytm_fix_is_verified_and_reopened_if_it_returns(engine, clock):
    box = Box(engine)
    for paise in (45000, 52000, 61000):
        silent_sale(engine, box, clock, paise)
    calm(engine, box, clock)
    engine.care_answer(view(engine)["ask"]["id"], True)
    engine.resolve_ticket(complaints(engine)[0]["id"])
    assert view(engine)["update"]["code"] == "VERIFYING"
    silent_sale(engine, box, clock, 70000)  # it comes back during the check
    reopened = complaints(engine)
    assert len(reopened) == 1 and "returned" in reopened[0]["data"]["note"]
    assert view(engine)["update"]["code"] == "REOPENED" and view(engine)["ask"] is None
    engine.resolve_ticket(reopened[0]["id"])
    clock.t += config.CARE_VERIFY + 1
    run(engine, box, clock, 1)
    assert view(engine)["update"]["code"] == "FIXED" and not complaints(engine)


def test_stuck_bank_payments_are_a_problem_of_their_own(engine, clock):
    box = Box(engine)
    for paise in (120000, 130000):
        engine.customer_pays(paise, "pending")
        run(engine, box, clock, config.BANK_TIMEOUT + 2)
        engine.bank_answers(True)
        run(engine, box, clock, 6)
    calm(engine, box, clock)
    ask = view(engine)["ask"]
    assert ask["problem"] == "BANK" and ask["count"] == 2
    lines = ask["evidence"]["incidents"]
    assert "pending beyond" in lines[0]["text"] and "cleared after" in lines[0]["text"]


def test_one_question_at_a_time(engine, clock):
    box = Box(engine)
    for _ in range(2):
        bad = engine.scan_qr("stranger9981@ybl", None)
        engine.confirm_fake_qr(engine.state()["cases"][0]["data"]["scan_id"])
        run(engine, box, clock, config.SIREN_COOLDOWN + 1)
        assert bad
    for paise in (45000, 52000, 61000):
        silent_sale(engine, box, clock, paise)
    calm(engine, box, clock)
    first = view(engine)["ask"]
    assert first["problem"] in ("QR", "SOUNDBOX")
    calm(engine, box, clock)
    assert view(engine)["ask"]["id"] == first["id"]  # the other problem waits its turn
    engine.care_answer(first["id"], True)
    calm(engine, box, clock)
    assert view(engine)["ask"]["problem"] != first["problem"]


# ---------------------------------------------------------------- voice
@pytest.mark.parametrize("text,reply", [
    ("हाँ भेजो", "send"), ("haan bhej do", "send"), ("होय, पाठवा", "send"), ("send", "send"),
    ("बाद में", "later"), ("अभी नहीं", "later"), ("मत भेजो", "later"), ("नंतर", "later"), ("nako", "later"),
    ("बॉक्स नहीं बोला", None), ("नहीं", None), ("450 आए", None), ("हाँ", None),
])
def test_care_reply(text, reply):
    assert language.care_reply(text) == reply


def test_voice_answer_and_payment_talk_do_not_collide(engine, clock):
    box = Box(engine)
    for paise in (45000, 52000, 61000):
        silent_sale(engine, box, clock, paise)
    calm(engine, box, clock)
    assert engine.ask("500 aaye bhejo")  # a payment question is still a payment question
    assert view(engine)["ask"] is not None
    calm(engine, box, clock)
    assert engine.ask("हाँ, भेज दो") == []
    assert complaints(engine)[0]["data"]["consent"].startswith("Shopkeeper approved by voice")
    with pytest.raises(Conflict):
        engine.care_answer("cmp_missing", True)


def test_time_pattern():
    import datetime as dt
    base = dt.datetime(2026, 11, 20, 18, 30).timestamp()
    assert care._time_pattern([base, base + 86400, base + 2 * 86400 + 1800]) == "3 of 3 between 18:00 and 20:00"
    assert care._time_pattern([base, base + 60, base + 120]) is None  # one burst on one day is not a pattern
    assert care._time_pattern([base, base + 6 * 3600, base + 12 * 3600]) is None


# ---------------------------------------------------------------- hosted (Render)
def test_hosted_mode_trusts_keys_not_addresses(engine):
    hosted = {"admin_key": "admin-secret", "phone_key": "phone-secret",
              "url": "https://drishti.example/?view=phone&key=phone-secret"}
    app = create_app(engine, run_loop=False, hosted=hosted)
    anyone = TestClient(app, base_url="https://drishti.example")
    assert anyone.get("/api/health").status_code == 200
    assert anyone.get("/api/state").status_code == 403  # even "testclient" is not trusted when hosted
    assert anyone.get("/api/state?key=phone-secret").status_code == 200
    assert anyone.post("/api/sim/pay", json={"amount_paise": 100}).status_code == 403  # phone cookie: shop only
    laptop = TestClient(app, base_url="https://drishti.example")
    assert laptop.get("/api/phone?key=admin-secret").json() == {"url": hosted["url"], "self_signed": False}
    assert laptop.post("/api/sim/pay", json={"amount_paise": 100}).status_code == 200  # cookie remembered
    assert TestClient(app, base_url="https://drishti.example").get("/api/state?key=wrong").status_code == 403


def test_send_with_nothing_waiting_is_not_a_payment_question(engine):
    assert engine.ask("हाँ, भेजो") == []
    assert engine.ask("alarm bajao") == []
    assert engine.state()["cases"] == []
