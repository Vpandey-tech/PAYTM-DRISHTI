"""Live check of the cloud keys in .env: Hindi/Marathi speech, speech-to-text, and receipt reading.

Uses only synthetic text and images. Never prints a key. Run: py scripts/live_check.py
"""
from __future__ import annotations

import base64
import io
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from backend import ai, config, language  # noqa: E402

failures = 0


def report(name: str, ok: bool, detail: str, started: float) -> None:
    global failures
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name:34} {time.time() - started:5.1f}s  {detail}")


print(f"Sarvam key: {'set' if config.sarvam_key() else 'MISSING'} | Gemini key: "
      f"{'set' if config.gemini_key() else 'MISSING'} | Gemini model: {config.gemini_models()[0]}")

# Voice round trip: speak a sentence, transcribe it, and check the amount and language Drishti understands.
SENTENCES = [
    ("hi", "450 रुपये आए पर साउंडबॉक्स नहीं बोला", [45000]),
    ("hi", "साढ़े चार सौ रुपये आए, बॉक्स चुप है", [45000]),
    ("hi", "बारह सौ रुपये का पेमेंट आया क्या", [120000]),
    ("hi", "पाँच सौ रुपये आए हैं", [50000]),
    ("hi", "अठारह हज़ार पाँच सौ रुपये आए हैं", [1850000]),
    ("mr", "साडेचारशे रुपये आले, बॉक्स बोलला नाही", [45000]),
    ("mr", "बाराशे रुपये आले आहेत का", [120000]),
]
for lang, sentence, expected in SENTENCES:
    started = time.time()
    audio = ai.speak(sentence, lang)
    report(f"speak [{lang}]", bool(audio), f"{len(audio or b'')} bytes", started)
    if not audio:
        continue
    started = time.time()
    text, code = ai.transcribe(audio, "audio/wav" if audio[:4] == b"RIFF" else "audio/mpeg")
    amounts = [c.amount_paise for c in language.parse(text or "")]
    detected = language.detect(text or "", code)
    report(f"listen [{lang}]", amounts == expected and detected == lang,
           f"heard={text!r} amount={amounts} language={detected}", started)

# Receipt reading
if config.gemini_key():
    from PIL import Image, ImageDraw, ImageFont

    def picture(lines: list[str]) -> str:
        image = Image.new("RGB", (700, 520), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=30)
        for i, line in enumerate(lines):
            draw.text((40, 40 + i * 70), line, fill="black", font=font)
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return base64.b64encode(buffer.getvalue()).decode()

    started = time.time()
    model, got = ai.ask_vision(picture(["SAMPLE RECEIPT", "Payment Successful", "Amount: Rs 450",
                                   "Paid to: stranger9981@ybl", "UPI Ref No: 4332 9988 7766"]), "image/png")
    report("read a clear receipt", bool(got) and got["amount_paise"] == 45000
           and got["payee_vpa"] == "stranger9981@ybl" and got["utr"] == "433299887766", f"{model} {got}", started)
    started = time.time()
    model, got = ai.ask_vision(picture(["Grocery list", "Rice", "Sugar", "Tea"]), "image/png")
    report("refuse a non-receipt", model is not None and got is None, f"{model} {got}", started)
else:
    report("read receipt", False, "GEMINI_API_KEY missing", time.time())

print(f"\n{'ALL LIVE CHECKS PASSED' if not failures else f'{failures} check(s) failed'}")
sys.exit(1 if failures else 0)
