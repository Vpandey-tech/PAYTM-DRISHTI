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
               "{amt} आ गए हैं। साउंडबॉक्स ठीक कर रहा हूँ।", "{amt} आले आहेत. साउंडबॉक्स दुरुस्त करत आहे."),
    "ANNOUNCED": ("Announced and verified", "{amt} played on your box. Give the goods.",
                  "{amt} मिल गए। सामान दे दीजिए।", "{amt} मिळाले. माल द्या."),
    "BOX_OFF": ("Money received · box is off", "{amt} IS received, give the goods. The box is off: check its plug and charger.",
                "{amt} आ गए हैं, सामान दे दीजिए। साउंडबॉक्स बंद है, चार्जर और बिजली जाँचिए।",
                "{amt} आले आहेत, माल द्या. साउंडबॉक्स बंद आहे, चार्जर आणि वीज तपासा."),
    "BOX_BACK_LATE": ("Box is back on", "The box is back. {amt} had already arrived while it was off.",
                      "साउंडबॉक्स फिर चालू है। {amt} बंद रहते समय ही आ चुके थे।",
                      "साउंडबॉक्स पुन्हा सुरू आहे. {amt} बंद असतानाच आले होते."),
    "BANK_STUCK": ("Still stuck at the bank", "{amt} is still pending at the bank. Report it to your bank; if it never arrives, the customer's bank refunds them automatically.",
                   "{amt} कई दिन से बैंक में अटके हैं। अपने बैंक से बात कीजिए।",
                   "{amt} अनेक दिवस बँकेत अडकले आहेत. तुमच्या बँकेशी बोला."),
    "TECH_SENT": ("Technician on the way", "Paytm has sent a technician for your box. Payments shown here are safe.",
                  "पेटीएम ने तकनीशियन भेज दिया है, जल्द आएगा।", "पेटीएमने तंत्रज्ञ पाठवला आहे, लवकरच येईल."),
    "BANK_BATCH": ("Bank report sent", "{count} payments stuck at the bank ({list}; total {total}). One report sent; I will not repeat these. Watching new payments.",
                   "{count} पेमेंट बैंक में अटके हैं। मैंने एक साथ बैंक रिपोर्ट भेज दी है। अब नए पेमेंट पर नज़र है।",
                   "{count} पेमेंट बँकेत अडकले आहेत. मी एकत्र बँक रिपोर्ट पाठवली आहे. आता नवीन पेमेंटवर लक्ष आहे."),
    "BOX_DEAD": ("Money received · box needs a technician", "{amt} IS received, give the goods. Box is still off; technician called.",
                 "{amt} आ गए हैं, सामान दे दीजिए। साउंडबॉक्स बंद है, तकनीशियन बुलाया है।",
                 "{amt} आले आहेत, माल द्या. साउंडबॉक्स बंद आहे, तंत्रज्ञ बोलावला आहे."),
    "ALREADY": ("No new payment", "No NEW payment. {amt} was already announced at {time}.",
                "रुकिए। नया पेमेंट नहीं आया। {amt} पहले ही बोले जा चुके हैं।",
                "थांबा. नवीन पेमेंट आले नाही. {amt} आधीच सांगितले आहेत."),
    "PENDING": ("Bank still processing", "{amt} is not confirmed yet. Wait; I am watching the bank.",
                "रुकिए। {amt} अभी बैंक में अटके हैं। आते ही बताऊँगा।",
                "थांबा. {amt} अजून बँकेत अडकले आहेत. आल्यावर सांगेन."),
    "BANK_OVERDUE": ("Bank is taking too long", "{amt} still not confirmed. Do not give goods.",
                     "{amt} अभी तक बैंक से पक्के नहीं हुए।", "{amt} अजून बँकेकडून पक्के झाले नाहीत."),
    "BANK_CLEARED": ("Bank confirmed the payment", "The bank has confirmed {amt}.",
                     "बैंक से {amt} पक्के हो गए।", "बँकेकडून {amt} पक्के झाले."),
    "FAILED": ("Payment failed", "{amt} failed at the bank. Do not give goods.",
               "पेमेंट फेल हो गया है।", "पेमेंट अयशस्वी झाले आहे."),
    "STALE": ("No new payment", "The last {amt} was over 15 minutes ago. Do not give goods.",
              "नया पेमेंट नहीं आया।", "नवीन पेमेंट आले नाही."),
    "NOT_FOUND": ("No payment received", "No {claimed} payment in your account. Hold the goods and check your QR.",
                  "कोई पेमेंट नहीं आया। अपना क्यू आर जाँचिए।",
                  "कोणतेही पेमेंट आले नाही. तुमचा क्यू आर तपासा."),
    "DIGITS_MISMATCH": ("No payment with those digits", "No {claimed} payment ends with …{last4}. Please check the digits again.",
                        "{digits} पर ख़त्म होने वाला कोई पेमेंट नहीं आया। अंक दोबारा जाँचिए।",
                        "{digits} ने संपणारे कोणतेही पेमेंट आले नाही. अंक पुन्हा तपासा."),
    "ALREADY_AT": ("Already announced earlier", "…{last4} is {amt} that came at {at} and was already announced. Check the time with the customer.",
                   "यह {amt} का पेमेंट {at} बजे आया था, पहले ही बोला जा चुका है। ग्राहक से समय मिलाइए।",
                   "हे {amt} चे पेमेंट {at} वाजता आले होते, आधीच सांगितले आहे. ग्राहकाशी वेळ जुळवा."),
    "AMOUNT_MISMATCH": ("Amount does not match", "That reference is for {amt}, not {claimed}. Do not give goods.",
                        "रकम मेल नहीं खाती। असली पेमेंट {amt} का है।",
                        "रक्कम जुळत नाही. खरे पेमेंट {amt} चे आहे."),
    "OTHER_SHOP": ("Paid to another shop", "That payment went to a different shop. Do not give goods.",
                   "यह पैसे दूसरी दुकान को गए हैं।", "हे पैसे दुसऱ्या दुकानाला गेले आहेत."),
    "WRONG_ACCOUNT": ("Paid to another account", "That money did not come to your account. Hold the goods and check your QR.",
                      "पैसे आपके खाते में नहीं आए। अपना क्यू आर जाँचिए।",
                      "पैसे तुमच्या खात्यात आले नाहीत. तुमचा क्यू आर तपासा."),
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
                      "अलार्म बजा रहा हूँ।", "अलार्म वाजवत आहे."),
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
    "BANK_DAY": "Daily check {day}: still pending at the bank",
    "BANK_ADVICE": "Told the shopkeeper to report it to their bank (a bank-side delay, not Paytm)",
    "POWER_CHECK": "Box is off: asked the shopkeeper to check the plug; technician if still off after {secs}s",
    "STILL_OFF": "Box still off after {secs}s",
    "TECH_SENT": "Paytm team dispatched a technician",
    "TECH_ALREADY": "A technician is already on the way for this outage",
    "TEAM_BANK": "Paytm team took over with the bank",
    "TEAM_FRAUD": "Paytm fraud team took over",
    "BATCHED": "Added to bank report {batch} with other stuck payments; no more alerts for it",
    "BATCH_SENT": "Sent one bank report for {count} stuck payments: {list}",
    "BATCH_CLEARED": "Cleared after the bank report; report updated",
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
                 "{count} payments got stuck at the bank this week. The delay is the bank's, not Paytm's; talk to your bank. Shall I also send Paytm the details?",
                 "इस हफ़्ते {count} पेमेंट बैंक में अटके। यह देरी बैंक की है, पेटीएम की नहीं, अपने बैंक से बात कीजिए। क्या पेटीएम को भी रिपोर्ट भेज दूँ? बोलिए, भेजो या बाद में।",
                 "या आठवड्यात {count} पेमेंट बँकेत अडकले. हा उशीर बँकेचा आहे, पेटीएमचा नाही, तुमच्या बँकेशी बोला. पेटीएमला पण रिपोर्ट पाठवू का? म्हणा, पाठवा किंवा नंतर."),
    "ASK_QR": ("Repeated problem: money not reaching you",
               "{count} times this week a customer's money did not reach your account. Shall I send Paytm the details to check?",
               "इस हफ़्ते {count} बार ग्राहक के पैसे आपके खाते में नहीं पहुँचे। क्या पेटीएम को जाँच के लिए भेज दूँ? बोलिए, भेजो या बाद में।",
               "या आठवड्यात {count} वेळा ग्राहकाचे पैसे तुमच्या खात्यात पोहोचले नाहीत. पेटीएमला तपासणीसाठी पाठवू का? म्हणा, पाठवा किंवा नंतर."),
    "FILED": ("Complaint sent to Paytm", "Complaint …{ref} sent with all the details. I will keep watching.",
              "शिकायत भेज दी। मैं नज़र रखूँगा।", "तक्रार पाठवली. मी लक्ष ठेवेन."),
    "VERIFYING": ("Paytm says it is fixed", "Paytm marked complaint …{ref} fixed. I am checking that it does not come back.",
                  "पेटीएम ने समस्या ठीक की है। मैं जाँच रहा हूँ।", "पेटीएमने समस्या दुरुस्त केली. मी तपासत आहे."),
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
