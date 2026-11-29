"""Create test media for the live phone check: spoken Hindi/Marathi clips and a camera view of the fake sticker."""
from __future__ import annotations

import base64
import io
import json
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402

from backend import ai, config  # noqa: E402

CLIPS = {
    "missing": ("hi", "पाँच सौ रुपये आए, पर बॉक्स नहीं बोला"),
    "alarm": ("hi", "हाँ, अलार्म बजाओ"),
    "pending": ("mr", "बाराशे रुपये आले आहेत का"),
}


def speech(lang: str, text: str, target: Path) -> None:
    body = json.dumps({"text": text, "model": "bulbul:v4-flash", "speaker": ai.SPEAKER, "output_audio_codec": "wav",
                       "speech_sample_rate": 16000, "target_language_code": f"{lang}-IN"}).encode()
    data = ai._post("https://api.sarvam.ai/text-to-speech", body,
                    {"api-subscription-key": config.sarvam_key(), "Content-Type": "application/json"}, 10)
    with wave.open(io.BytesIO(base64.b64decode(data["audios"][0]))) as source:
        params, frames = source.getparams(), source.readframes(source.getnframes())
    silence = lambda seconds: b"\0" * (int(params.framerate * seconds) * params.sampwidth * params.nchannels)
    with wave.open(str(target), "wb") as out:
        out.setparams(params)
        out.writeframes(silence(0.6) + frames + silence(20))  # a long pause, so the clip does not restart mid-test


def camera(target: Path) -> None:
    sticker = Image.open(config.ROOT / "public" / "samples" / "fake_sticker.png").convert("L")
    frame = Image.new("L", (640, 480), 255)
    frame.paste(sticker.resize((400, 400), Image.NEAREST), (120, 40))
    colour = bytes([128]) * (320 * 240 * 2)
    with target.open("wb") as out:
        out.write(b"YUV4MPEG2 W640 H480 F10:1 Ip A1:1 C420jpeg\n")
        for _ in range(10):
            out.write(b"FRAME\n" + frame.tobytes() + colour)


folder = Path(sys.argv[1])
folder.mkdir(parents=True, exist_ok=True)
camera(folder / "camera.y4m")
for name, (lang, text) in CLIPS.items():
    speech(lang, text, folder / f"{name}.wav")
print("media ready")
