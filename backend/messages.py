"""Everything Drishti says. The shop hears short Hindi or Marathi: amounts only, never account names.

The English line is a subtitle for the screen and is never spoken.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any


def rupees(paise: int | None) -> str:
    if paise is None:
        return "₹?"
    whole, part = divmod(int(paise), 100)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join([head, *groups, tail])
    return f"₹{s}.{part:02d}" if part else f"₹{s}"


def spoken_amount(text: str) -> str:
    """Turn "₹18,500" into "18500 रुपये", which every voice pronounces correctly."""
    number = text.lstrip("₹").replace(",", "")
    whole, _, paise = number.partition(".")
    return f"{whole} रुपये {int(paise)} पैसे" if paise else f"{whole} रुपये"


def mask(vpa: str) -> str:
    local, _, handle = vpa.partition("@")
    return f"{local[:3]}***@{handle}"


def clock(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


# code -> (screen title, English subtitle, spoken Hindi, spoken Marathi)
CASES: dict[str, tuple[str, str, str, str]] = {
    "SENDING": ("Payment confirmed", "{amt} received. Announcing it on your box.",
                "{amt} मिल गए।", "{amt} मिळाले."),
    "FIXING": ("Confirmed · fixing your box", "{amt} is confirmed. Fixing your silent box.",
               "{amt} आ गए हैं। साउंडबॉक्स ठीक कर रही हूँ।", "{amt} आले आहेत. साउंडबॉक्स दुरुस्त करत आहे."),
    "ANNOUNCED": ("Announced and verified", "{amt} played on your box. Give the goods.",
                  "{amt} मिल गए। सामान दे दीजिए।", "{amt} मिळाले. माल द्या."),
    "BOX_DEAD": ("Money received · box needs a technician", "{amt} IS received, give the goods. Box is dead; technician called.",
                 "{amt} आ गए हैं, सामान दे दीजिए। साउंडबॉक्स बंद है, तकनीशियन बुलाया है।",
                 "{amt} आले आहेत, माल द्या. साउंडबॉक्स बंद आहे, तंत्रज्ञ बोलावला आहे."),
    "ALREADY": ("No new payment", "No NEW payment. {amt} was already announced at {time}.",
                "रुकिए। नया पेमेंट नहीं आया। {amt} पहले ही बोले जा चुके हैं।",
                "थांबा. नवीन पेमेंट आले नाही. {amt} आधीच सांगितले आहेत."),
    "PENDING": ("Bank still processing", "{amt} is not confirmed yet. Wait; I am watching the bank.",
                "रुकिए। {amt} अभी बैंक में अटके हैं। आते ही बताऊँगी।",
                "थांबा. {amt} अजून बँकेत अडकले आहेत. आल्यावर सांगेन."),
    "BANK_OVERDUE": ("Bank is taking too long", "{amt} still not confirmed. Do not give goods.",
                     "{amt} अभी पक्के नहीं हुए। सामान मत दीजिए।", "{amt} अजून पक्के नाहीत. माल देऊ नका."),
    "BANK_CLEARED": ("Bank confirmed the payment", "The bank has confirmed {amt}.",
                     "बैंक से {amt} पक्के हो गए।", "बँकेकडून {amt} पक्के झाले."),
    "FAILED": ("Payment failed", "{amt} failed at the bank. Do not give goods.",
               "पेमेंट फेल हो गया है। सामान मत दीजिए।", "पेमेंट अयशस्वी झाले आहे. माल देऊ नका."),
    "STALE": ("No new payment", "The last {amt} was over 15 minutes ago. Do not give goods.",
              "नया पेमेंट नहीं आया। सामान मत दीजिए।", "नवीन पेमेंट आले नाही. माल देऊ नका."),
    "NOT_FOUND": ("No payment received", "No {claimed} payment in your account. Hold the goods and check your QR.",
                  "कोई पेमेंट नहीं आया। सामान मत दीजिए। अपना क्यू आर जाँचिए।",
                  "कोणतेही पेमेंट आले नाही. माल देऊ नका. तुमचा क्यू आर तपासा."),
    "DIGITS_MISMATCH": ("Those digits do not match", "No payment ends with those digits. Do not give goods.",
                        "ये अंक किसी पेमेंट से नहीं मिलते। सामान मत दीजिए।", "हे अंक कोणत्याही पेमेंटशी जुळत नाहीत. माल देऊ नका."),
    "AMOUNT_MISMATCH": ("Amount does not match", "That reference is for {amt}, not {claimed}. Do not give goods.",
                        "रकम मेल नहीं खाती। असली पेमेंट {amt} का है। सामान मत दीजिए।",
                        "रक्कम जुळत नाही. खरे पेमेंट {amt} चे आहे. माल देऊ नका."),
    "OTHER_SHOP": ("Paid to another shop", "That payment went to a different shop. Do not give goods.",
                   "यह पैसे दूसरी दुकान को गए हैं। सामान मत दीजिए।", "हे पैसे दुसऱ्या दुकानाला गेले आहेत. माल देऊ नका."),
    "WRONG_ACCOUNT": ("Paid to another account", "That money did not come to your account. Hold the goods and check your QR.",
                      "पैसे आपके खाते में नहीं आए। सामान मत दीजिए। अपना क्यू आर जाँचिए।",
                      "पैसे तुमच्या खात्यात आले नाहीत. माल देऊ नका. तुमचा क्यू आर तपासा."),
    "WHICH_ONE": ("Which payment?", "{count} payments of {claimed}. Say the last four digits.",
                  "{claimed} के {count} पेमेंट हैं। आखिरी चार अंक बताइए।", "{claimed} ची {count} पेमेंट आहेत. शेवटचे चार अंक सांगा."),
    "NEED_AMOUNT": ("How much was paid?", "Say the amount the customer paid.",
                    "कितने रुपये का पेमेंट था?", "किती रुपयांचे पेमेंट होते?"),
    "SPEAKER_REPORTED": ("Technician requested", "Speaker fault reported. Technician called; nothing is announced twice.",
                         "स्पीकर की शिकायत दर्ज हुई। तकनीशियन बुलाया है।", "स्पीकरची तक्रार नोंदवली. तंत्रज्ञ बोलावला आहे."),
    "QR_OK": ("Your QR is genuine", "This QR pays into your account.",
              "आपका क्यू आर सही है।", "तुमचा क्यू आर बरोबर आहे."),
    "QR_UNREADABLE": ("Not a payment QR", "I could not read a UPI payment QR. Show it again.",
                      "क्यू आर पढ़ा नहीं गया। दोबारा दिखाइए।", "क्यू आर वाचता आला नाही. पुन्हा दाखवा."),
    "QR_MISMATCH": ("This QR is not yours", "This QR pays another account. If it is fake, say “alarm bajao”.",
                    "सावधान! यह क्यू आर आपका नहीं है। नकली हो तो बोलिए, अलार्म बजाओ।",
                    "सावधान! हा क्यू आर तुमचा नाही. बनावट असल्यास म्हणा, अलार्म वाजवा."),
    "SIREN_SENDING": ("Sounding the alarm", "Sending the alarm to your box. Paytm fraud team informed.",
                      "अलार्म बजा रही हूँ।", "अलार्म वाजवत आहे."),
    "SIREN_ON": ("Fake QR alarm sounded", "Remove the sticker now. Paytm fraud team informed.",
                 "सावधान! नकली क्यू आर। इसे तुरंत हटाइए।", "सावधान! बनावट क्यू आर. तो लगेच काढा."),
    "SIREN_FAILED": ("Alarm could not play · remove the sticker", "Box did not respond. Remove the fake QR now.",
                     "साउंडबॉक्स बंद है। नकली क्यू आर अभी हटाइए।", "साउंडबॉक्स बंद आहे. बनावट क्यू आर आत्ताच काढा."),
    "RECEIPT_UNREADABLE": ("Receipt could not be read", "I could not read that receipt, so I am not judging it. Say the amount.",
                           "रसीद पढ़ी नहीं गई। रकम बताइए।", "पावती वाचता आली नाही. रक्कम सांगा."),
}

STEPS: dict[str, str] = {
    "PAID": "Paytm ledger shows {amt} settled",
    "ASKED": "Shopkeeper said: “{text}”",
    "LEDGER": "Checked Paytm ledger: {result}",
    "PUSHED": "Signed command sent to the box",
    "NO_ACK": "No confirmation from the box within {secs}s",
    "BOX_ALIVE": "Box is reachable (heartbeat {age}s ago) but did not confirm: stuck push session",
    "BOX_GONE": "Box is not reachable (last heartbeat {age})",
    "RESET": "Sent a remote session reset to the box",
    "RESET_OK": "Box reconnected after the reset",
    "RESENT": "Sent a fresh signed command",
    "CONFIRMED": "Box verified the signature and confirmed playback",
    "REJECTED": "Box refused the command ({reason})",
    "ESCALATED": "Opened a {ticket} ticket for a human",
    "BOX_BACK": "Box is back online, trying once more",
    "WATCHING": "Watching the bank; nothing is announced yet",
    "BANK_OK": "Bank reports success, ledger updated",
    "BANK_FAIL": "Bank reports failure, nothing announced",
    "BANK_LATE": "No answer from the bank within {secs}s",
    "QR_READ": "Read standee QR: pays {vpa} (your account is {mine})",
    "OWNER_OK": "Shopkeeper confirmed the sticker is fake",
    "SPEAKER": "Shopkeeper reports the speaker was not audible",
}


# The care agent's few sentences: a question when a problem repeats, then short news about the complaint.
CARE: dict[str, tuple[str, str, str, str]] = {
    "ASK_SOUNDBOX": ("Repeated problem: silent Soundbox",
                     "Your Soundbox went silent {count} times this week. Shall I send Paytm a complaint with the details?",
                     "आपका साउंडबॉक्स इस हफ़्ते {count} बार चुप रहा। क्या पेटीएम को शिकायत भेज दूँ? बोलिए, भेजो या बाद में।",
                     "तुमचा साउंडबॉक्स या आठवड्यात {count} वेळा शांत राहिला. पेटीएमला तक्रार पाठवू का? म्हणा, पाठवा किंवा नंतर."),
    "ASK_BANK": ("Repeated problem: payments stuck at the bank",
                 "{count} payments got stuck at the bank this week. Shall I send Paytm a complaint with the details?",
                 "इस हफ़्ते {count} पेमेंट बैंक में अटके। क्या पेटीएम को शिकायत भेज दूँ? बोलिए, भेजो या बाद में।",
                 "या आठवड्यात {count} पेमेंट बँकेत अडकले. पेटीएमला तक्रार पाठवू का? म्हणा, पाठवा किंवा नंतर."),
    "ASK_QR": ("Repeated problem: fake QR at your shop",
               "A fake QR was found at your shop {count} times this week. Shall I ask Paytm for a fraud check and a safer standee?",
               "इस हफ़्ते आपकी दुकान पर {count} बार नकली क्यू आर मिला। क्या पेटीएम को शिकायत भेज दूँ? बोलिए, भेजो या बाद में।",
               "या आठवड्यात तुमच्या दुकानात {count} वेळा बनावट क्यू आर सापडला. पेटीएमला तक्रार पाठवू का? म्हणा, पाठवा किंवा नंतर."),
    "FILED": ("Complaint sent to Paytm", "Complaint …{ref} sent with all the details. I will keep watching.",
              "शिकायत भेज दी। मैं नज़र रखूँगी।", "तक्रार पाठवली. मी लक्ष ठेवेन."),
    "VERIFYING": ("Paytm says it is fixed", "Paytm marked complaint …{ref} fixed. I am checking that it does not come back.",
                  "पेटीएम ने समस्या ठीक की है। मैं जाँच रही हूँ।", "पेटीएमने समस्या दुरुस्त केली. मी तपासत आहे."),
    "FIXED": ("Fix confirmed", "No repeat since Paytm's fix. Complaint …{ref} is closed.",
              "समस्या ठीक हो गई। शिकायत बंद।", "समस्या सुटली. तक्रार बंद."),
    "REOPENED": ("Problem came back", "It happened again after the fix, so I re-opened complaint …{ref}. Nothing for you to do.",
                 "समस्या फिर आई। मैंने शिकायत दोबारा खोल दी है।", "समस्या पुन्हा आली. मी तक्रार पुन्हा उघडली आहे."),
}


def render_care(code: str, data: dict[str, Any], lang: str) -> dict[str, str]:
    title, english, hindi, marathi = CARE[code]
    values = _Blank(data)
    return {"title": title, "message": (marathi if lang == "mr" else hindi).format_map(values),
            "message_en": english.format_map(values)}


class _Blank(dict):
    def __missing__(self, key: str) -> str:
        return "—"


def render_case(code: str, data: dict[str, Any], lang: str) -> dict[str, str]:
    title, english, hindi, marathi = CASES[code]
    local = marathi if lang == "mr" else hindi
    spoken = _Blank(data)
    for field in ("amt", "claimed"):
        if str(data.get(field, "")).startswith("₹"):
            spoken[field] = spoken_amount(str(data[field]))
    spoken.setdefault("claimed", "या रकमे" if lang == "mr" else "इस रकम")
    return {
        "title": title,
        "message": local.format_map(spoken),
        "message_en": english.format_map(_Blank({"claimed": "such", **data})),
    }


def render_step(code: str, data: dict[str, Any]) -> str:
    return STEPS[code].format_map(_Blank(data))
