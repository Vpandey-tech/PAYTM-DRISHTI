import asyncio
import logging
import sys
import threading

import uvicorn

from backend import ai, config, messages
from backend.app import create_app


def prepare_voice() -> None:
    """Record the demo sentences once, so they play instantly and still work if the internet drops."""
    demo = [("ANNOUNCED", "₹450"), ("FIXING", "₹450"), ("ALREADY", "₹450"), ("BOX_DEAD", "₹450"), ("PENDING", "₹1,200"),
            ("BANK_CLEARED", "₹1,200"), ("ANNOUNCED", "₹1,200"),
            ("NOT_FOUND", ""), ("STALE", "₹777"), ("QR_MISMATCH", ""), ("QR_OK", ""), ("NEED_AMOUNT", "")]
    for lang in ("hi", "mr"):
        for paise in (45000, 120000):
            money = messages.spoken_amount(messages.rupees(paise))
            line = f"पेटीएम वर {money} प्राप्त झाले" if lang == "mr" else f"पेटीएम पर {money} प्राप्त हुए"
            if ai.speak(line, lang) is None:
                return
        ai.speak("सावधान! बनावट क्यू आर." if lang == "mr" else "सावधान! नकली क्यू आर।", lang)
        for code, amount in demo:
            ai.speak(messages.render_case(code, {"amt": amount} if amount else {}, lang)["message"], lang)
        for code, count in (("ASK_SOUNDBOX", 3), ("ASK_BANK", 2), ("ASK_QR", 2), ("FILED", 0)):
            ai.speak(messages.render_care(code, {"count": count}, lang)["message"], lang)
    logging.getLogger("drishti").info("demo voice is ready")


def hosted_access() -> dict[str, str]:
    import secrets

    admin = config.ACCESS_KEY or secrets.token_urlsafe(18)
    phone_key = config.PHONE_KEY or secrets.token_urlsafe(18)
    base = config.PUBLIC_URL or f"http://localhost:{config.PORT}"
    if not config.ACCESS_KEY:
        logging.getLogger("drishti").warning("DRISHTI_ACCESS_KEY is not set; a temporary one was made: %s/?key=%s",
                                             base, admin)
    return {"admin_key": admin, "phone_key": phone_key, "url": f"{base}/?view=phone&key={phone_key}"}


async def serve(phone: bool) -> None:
    if config.HOSTED:
        app = create_app(hosted=hosted_access())
        print(f"Paytm Drishti (hosted) listening on port {config.PORT}", flush=True)
        await uvicorn.Server(uvicorn.Config(app, host=config.HOST, port=config.PORT, log_level="warning",
                                            proxy_headers=True, forwarded_allow_ips="*")).serve()
        return
    link = None
    if phone:
        from backend import network

        address = network.lan_address()
        key = network.pairing_key(config.DATA_DIR)
        cert, cert_key = network.certificate(config.DATA_DIR / "tls", address)
        link = {"host": address, "key": key, "url": f"https://{address}:{network.PHONE_PORT}/?view=phone&key={key}"}
    app = create_app(phone=link)
    servers = [uvicorn.Server(uvicorn.Config(app, host=config.HOST, port=config.PORT, log_level="warning"))]
    if link:
        servers.append(uvicorn.Server(uvicorn.Config(
            app, host=link["host"], port=network.PHONE_PORT, log_level="warning", lifespan="off",
            ssl_certfile=str(cert), ssl_keyfile=str(cert_key))))
        print(f"Phone (same network): {link['url']}", flush=True)
    print(f"Paytm Drishti running at http://{config.HOST}:{config.PORT}", flush=True)
    tasks = [asyncio.create_task(server.serve()) for server in servers]
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for server in servers:
        server.should_exit = True
    await asyncio.gather(*tasks)


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
if not (config.ROOT / "dist" / "index.html").exists():
    raise SystemExit("Web page not built yet. Run: npm run build")
if config.sarvam_key():
    threading.Thread(target=prepare_voice, daemon=True).start()
try:
    asyncio.run(serve("--phone" in sys.argv))
except KeyboardInterrupt:
    pass
