"""One local server: JSON API, the background agent loop and the built web page."""
from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import logging
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import ai, config, language, store
from backend.engine import Conflict, Engine

log = logging.getLogger("drishti")


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=300)


class Voice(BaseModel):
    audio_base64: str = Field(max_length=4_000_000)
    mime: str = Field(default="audio/wav", max_length=80)
    hands_free: bool = False


class Speak(BaseModel):
    text: str = Field(min_length=1, max_length=450)
    lang: Literal["hi", "mr"] = "hi"


class Scan(BaseModel):
    qr: str = Field(max_length=1000)


class Confirm(BaseModel):
    scan_id: str = Field(max_length=40)


class Receipt(BaseModel):
    image_base64: str = Field(max_length=8_000_000)
    mime: Literal["image/png", "image/jpeg", "image/webp"] = "image/png"


class Speaker(BaseModel):
    rrn: str = Field(pattern=r"^\d{12}$")


class Action(BaseModel):
    action: Literal["done"] = "done"


class CareAnswer(BaseModel):
    send: bool


class Ack(BaseModel):
    id: str = Field(max_length=40)
    jti: str = Field(max_length=64)
    ok: bool
    code: str = Field(default="", max_length=40)


class AttackResult(BaseModel):
    name: str = Field(max_length=80)
    blocked: bool
    code: str = Field(max_length=40)


class AttackReport(BaseModel):
    id: str = Field(max_length=40)
    results: list[AttackResult] = Field(max_length=10)


class BoxMode(BaseModel):
    mode: Literal["ok", "stale", "off"]


class Sync(BaseModel):
    box_id: str = Field(min_length=4, max_length=64)
    claim: bool = False
    public_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    acks: list[Ack] = Field(default_factory=list, max_length=20)
    attack_results: AttackReport | None = None


class Pay(BaseModel):
    amount_paise: int = Field(gt=0, le=config.MAX_PAISE)
    kind: Literal["success", "pending", "fake_qr"] = "success"


class Bank(BaseModel):
    success: bool = True


def parse_qr(text: str) -> tuple[str | None, str | None]:
    """Return (payee address, payee name) from a UPI QR string, or (None, None) if it is not unambiguous."""
    parsed = urlparse(text.strip())
    if parsed.scheme.lower() != "upi" or parsed.netloc.lower() != "pay":
        return None, None
    query = parse_qs(parsed.query)
    addresses = {v.strip().lower() for v in query.get("pa", [])}
    if len(addresses) != 1:
        return None, None  # missing or conflicting payee addresses
    vpa = addresses.pop()
    local, _, handle = vpa.partition("@")
    if not local or not handle or "@" in handle or len(vpa) > 100 or any(c.isspace() for c in vpa):
        return None, None
    return vpa, (query.get("pn", [""])[0].strip()[:80] or None)


LOCAL_CLIENTS = ("127.0.0.1", "::1", "testclient")
LAPTOP_ONLY = ("/api/sim/", "/api/tickets/", "/api/phone")


def create_app(engine: Engine | None = None, run_loop: bool = True, phone: dict[str, str] | None = None,
               hosted: dict[str, str] | None = None) -> FastAPI:
    """phone: same-Wi-Fi pairing {host, key, url}. hosted: cloud mode {admin_key, phone_key, url}.

    Local: this computer is trusted; a paired phone gets the shop's features only.
    Hosted: nobody is trusted by address. The access key opens the dashboard, the phone key opens the phone view.
    """
    engine = engine or Engine(str(config.DATA_DIR / "drishti.db"),
                              store.load_signing_key(config.DATA_DIR / "signing.key"))

    async def agent_loop() -> None:
        while True:
            try:
                await asyncio.to_thread(engine.tick)
            except Exception:
                log.exception("agent tick failed")
            await asyncio.sleep(0.4)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(agent_loop()) if run_loop else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Paytm Drishti", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = engine

    @app.middleware("http")
    async def json_only(request: Request, call_next):
        # Another website cannot send JSON here without a cross-origin permission that is never granted.
        if request.method == "POST" and not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"detail": "JSON only"}, status_code=415)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    keys = {"admin": hosted["admin_key"] if hosted else "", "phone": (hosted or {}).get("phone_key") or
            (phone or {}).get("key", "")}

    def matches(offered: str, role: str) -> bool:
        return bool(keys[role]) and hmac.compare_digest(offered.encode(), keys[role].encode())

    def role_of(request: Request) -> tuple[str | None, str | None]:
        """(role, key to remember in a cookie)."""
        if not hosted and request.client and request.client.host in LOCAL_CLIENTS:
            return "admin", None
        offered = request.query_params.get("key") or ""
        for role in ("admin", "phone"):
            if offered and matches(offered, role):
                return role, offered
            if matches(request.cookies.get(f"drishti_{role}", ""), role):
                return role, None
        return None, None

    @app.middleware("http")
    async def keyed_access(request: Request, call_next):
        """Only the laptop (or the access key) reaches demo and team controls; the phone key reaches the shop's view."""
        path = request.url.path
        role, remember = role_of(request)
        if path.startswith("/api/") and path != "/api/health":
            if role is None:
                return JSONResponse({"detail": "Open Drishti with your access link"}, status_code=403)
            if role == "phone" and path.startswith(LAPTOP_ONLY):
                return JSONResponse({"detail": "Available only on the laptop"}, status_code=403)
        response = await call_next(request)
        if role and (remember or role == "phone"):
            response.set_cookie(f"drishti_{role}", keys[role], httponly=True, secure=True, samesite="strict",
                                max_age=30 * 86400)
        return response

    if not hosted:  # on a laptop, refuse other host names (DNS rebinding); a cloud host sits behind its own proxy
        hosts = ["127.0.0.1", "localhost", "testserver"] + ([] if config.HOST == "127.0.0.1" else [config.HOST])
        if phone:
            hosts.append(phone["host"])
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.exception_handler(Conflict)
    async def conflict(_: Request, exc: Conflict):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/api/state")
    def state(lang: Literal["auto", "hi", "mr"] = "auto"):
        return {**engine.state(lang), "ai": {"voice": bool(config.sarvam_key()), "vision": bool(config.gemini_key())}}

    @app.get("/api/box/config")
    def box_config():
        return {"device_id": config.DEVICE_ID, "public_key": bytes(engine.key.verify_key).hex()}

    @app.post("/api/box/sync")
    def box_sync(body: Sync):
        report = body.attack_results.model_dump() if body.attack_results else None
        return engine.box_sync(body.box_id, body.claim, [a.model_dump() for a in body.acks], body.public_key, report)

    @app.post("/api/ask")
    def ask(body: Ask):
        return {"cases": engine.ask(body.text)}

    @app.post("/api/voice")
    def voice(body: Voice):
        try:
            audio = base64.b64decode(body.audio_base64.split(",")[-1], validate=True)
        except binascii.Error as exc:
            raise HTTPException(400, "Bad audio") from exc
        text, code = ai.transcribe(audio, body.mime)
        # In hands-free mode ordinary shop chatter must not create cases.
        ignored = bool(text and body.hands_free and not (
            language.is_payment_talk(text) or language.confirms_alarm(text) or language.care_reply(text)))
        return {"transcript": text, "ignored": ignored,
                "cases": engine.ask(text, code) if text and not ignored else []}

    @app.post("/api/tts")
    def tts(body: Speak):
        audio = ai.speak(body.text, body.lang)
        return Response(audio, media_type="audio/mpeg") if audio else Response(status_code=204)

    @app.post("/api/scan")
    def scan(body: Scan):
        vpa, name = parse_qr(body.qr)
        mine = config.BOUND_VPA.lower()
        # The scanner shows exactly which account the QR pays, and whether it was reported to Paytm.
        case_id = engine.scan_qr(vpa, name)
        return {"case": case_id, "scan_id": engine.case_data(case_id).get("scan_id"), "vpa": vpa, "name": name, "mine": mine,
                "match": vpa == mine if vpa else None, "reported": bool(vpa and vpa != mine)}

    @app.post("/api/scan/confirm")
    def confirm(body: Confirm):
        return {"case": engine.confirm_fake_qr(body.scan_id)}

    @app.post("/api/receipt")
    def receipt(body: Receipt):
        return {"case": engine.receipt(ai.read_receipt(body.image_base64.split(",")[-1], body.mime))}

    @app.post("/api/speaker-report")
    def speaker(body: Speaker):
        return {"case": engine.report_speaker(body.rrn)}

    @app.post("/api/care/{complaint_id}")
    def care_answer(complaint_id: str, body: CareAnswer):
        engine.care_answer(complaint_id, body.send)
        return {"ok": True}

    @app.post("/api/tickets/{ticket_id}")
    def ticket(ticket_id: str, body: Action):
        engine.resolve_ticket(ticket_id)
        return {"ok": True}

    # Demo-world controls: they stand in for the customer, the bank and an attacker.
    @app.post("/api/sim/pay")
    def sim_pay(body: Pay):
        return engine.customer_pays(body.amount_paise, body.kind)

    @app.post("/api/sim/bank")
    def sim_bank(body: Bank):
        return engine.bank_answers(body.success)

    @app.post("/api/sim/attack")
    def sim_attack():
        return {"sent": len(engine.attack_samples())}

    @app.post("/api/sim/box")
    def sim_box(body: BoxMode):
        engine.set_box_mode(body.mode)
        return {"ok": True}

    @app.get("/api/phone")
    def phone_link():
        if hosted:
            return {"url": hosted["url"], "self_signed": False}
        return {"url": phone["url"] if phone else None, "self_signed": True}

    @app.post("/api/sim/reset")
    def sim_reset():
        engine.reset()
        return {"ok": True}

    dist = config.ROOT / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    return app
