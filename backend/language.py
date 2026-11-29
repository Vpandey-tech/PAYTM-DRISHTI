"""Understand Hindi, Marathi and Hinglish payment complaints without needing the internet."""
from __future__ import annotations

import re
import unicodedata

from backend import config
from backend.rules import Claim

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _clean(text: str) -> str:
    """One Unicode spelling, ASCII digits, lower case, no invisible characters."""
    text = unicodedata.normalize("NFC", text or "").translate(_DIGITS).lower()
    return re.sub(r"[\u200b-\u200f\ufeff\u2060]", "", text)

_UNITS: dict[str, float] = {}
for _value, _words in {
    1: "ek एक", 2: "do don दो दोन", 3: "teen tin तीन", 4: "char chaar चार",
    5: "paanch panch pach paach पांच पाँच पाच", 6: "chhe chah che saha sahaa छह छः सहा", 7: "saat sat सात",
    8: "aath आठ", 9: "nau nav नौ नऊ", 10: "das dus daha दस दहा", 11: "gyarah gyara akra ग्यारह अकरा",
    12: "barah baarah bara baara बारह बारा", 13: "terah tera तेरह तेरा", 14: "chaudah choudah chauda चौदह चौदा",
    15: "pandrah pandra pandhra पंद्रह पंधरा", 16: "solah sola सोलह सोळा", 17: "satrah satra सत्रह सतरा",
    18: "atharah athara अठारह अठरा", 19: "unnis ekonis उन्नीस एकोणीस", 20: "bees bis vees vis बीस वीस",
    25: "pachees pachis pachvis पच्चीस पंचवीस", 30: "tees tis तीस", 40: "chalis chaalis chalees चालीस चाळीस",
    50: "pachas pachaas pannas पचास पन्नास", 60: "saath sath साठ", 70: "sattar सत्तर",
    75: "pachattar पचहत्तर पंच्याहत्तर", 80: "assi ainshi अस्सी ऐंशी", 90: "nabbe navvad नब्बे नव्वद",
    1.5: "dedh deedh डेढ़ डेढ दीड", 2.5: "dhai dhaai adich ढाई अढ़ाई अडीच",
}.items():
    for _w in _words.split():
        _UNITS[unicodedata.normalize("NFC", _w)] = _value
for _value, _word in enumerate(("one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                "fifteen sixteen seventeen eighteen nineteen twenty").split(), start=1):
    _UNITS[_word] = _value
_UNITS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90})

_MULT = {w: 100 for w in "sau सौ शे hundred".split()}
_MULT.update({w: 1000 for w in "hazar hazaar hajar hazzar thousand हजार हज़ार".split()})
_MULT.update({w: 100000 for w in "lakh lac लाख".split()})
_WEAK_HUNDRED = {"she", "so"}  # ordinary English words unless a number comes right before them
_MODIFIER = {"saadhe": 0.5, "sadhe": 0.5, "sade": 0.5, "saade": 0.5, "साढ़े": 0.5, "साढे": 0.5, "साडे": 0.5,
             "sava": 0.25, "sawa": 0.25, "सवा": 0.25, "paune": -0.25, "पौने": -0.25, "पावणे": -0.25}
_WHOLE = {"shambhar": 100, "शंभर": 100}
_MULT = {unicodedata.normalize("NFC", k): v for k, v in _MULT.items()}
_MODIFIER = {unicodedata.normalize("NFC", k): v for k, v in _MODIFIER.items()}
_MONEY_WORDS = r"(?:₹|rs\.?|inr|rupees?|rupaye|rupaiye|rupay|rupya|rupiya|रुपये|रुपए|रुपया|रु\.?)"
_COUNT_WORDS = (r"(?:baje|din|minutes?|minit|mins?|ghante|ghanta|baar|times?|vela|log|customers?|seconds?|"
                r"बजे|दिन|मिनट|मिनिटे|मिनिट|तास|घंटे|बार|वेळा|ग्राहक)")


def _split_word(word: str) -> list[str]:
    """Split joined forms such as साडेचारशे or saadechaarshe into their parts."""
    if word in _UNITS or word in _MULT or word in _MODIFIER or word in _WHOLE:
        return [word]
    for prefix in sorted(_MODIFIER, key=len, reverse=True):
        if word.startswith(prefix) and len(word) > len(prefix):
            rest = _split_word(word[len(prefix):])
            if all(r in _UNITS or r in _MULT or r in _WEAK_HUNDRED for r in rest):
                return [prefix, *rest]
    for suffix in ("शे", "she"):
        if word.endswith(suffix) and word[: -len(suffix)] in _UNITS:
            return [word[: -len(suffix)], suffix]
    return [word]


def _words_to_digits(text: str) -> str:
    """Rewrite spoken amounts ("saade chaar sau") as "₹450"; leave other words alone."""
    tokens: list[str] = []
    for raw in re.findall(r"\d+(?:,\d+)*(?:\.\d+)?|[^\s\d,.!?;:।]+|[,.!?;:।]", text):
        tokens.extend(_split_word(raw))

    out: list[str] = []
    i = 0
    while i < len(tokens):
        total = group = 0.0
        unit: float | None = None
        modifier = 0.0
        multiplied = False
        j = i
        while j < len(tokens):
            tok = tokens[j]
            is_digit = re.fullmatch(r"\d+(?:\.\d+)?", tok) is not None
            next_is_mult = j + 1 < len(tokens) and (tokens[j + 1] in _MULT or tokens[j + 1] in _WEAK_HUNDRED)
            if tok == "and" and multiplied and j + 1 < len(tokens) and tokens[j + 1] in _UNITS:
                pass  # "four hundred and fifty"
            elif tok in _MODIFIER:
                modifier = _MODIFIER[tok]
            elif tok in _UNITS:
                unit = (unit or 0) + _UNITS[tok]
            elif is_digit and unit is None and next_is_mult:
                unit = float(tok)
            elif tok in _WHOLE:
                group += _WHOLE[tok]
                multiplied = True
            elif tok in _MULT or (tok in _WEAK_HUNDRED and unit is not None):
                factor = _MULT.get(tok, 100)
                if factor == 100:
                    group += ((unit if unit is not None else 1) + modifier) * 100
                else:
                    head = group + (unit or 0)
                    total += ((head or 1) + modifier) * factor
                    group = 0
                unit, modifier, multiplied = None, 0.0, True
            else:
                break
            j += 1
        if j == i:
            out.append(tokens[i])
            i += 1
            continue
        followed_by_money = j < len(tokens) and re.fullmatch(_MONEY_WORDS, tokens[j]) is not None
        if multiplied or (followed_by_money and unit is not None):
            value = round(total + group + (unit or 0), 2)
            out.append(f"₹{int(value) if value == int(value) else value}")
        else:
            out.extend(tokens[i:j])
        i = j
    return " ".join(out)


def _to_paise(number: str) -> int | None:
    rupees, _, paise = number.replace(",", "").partition(".")
    value = int(rupees) * 100 + int((paise + "00")[:2])
    return value if 0 < value <= config.MAX_PAISE else None


def parse(text: str) -> list[Claim]:
    """Return one claim per distinct amount. A claim with no amount means we must ask."""
    t = _clean((text or "")[:600])
    t = re.sub(r"\S+@\S+", " ", t)                                    # account handles
    t = re.sub(r"\bsb[\s_-]*(?:mum[\s_-]*)?\d{3,}\b", " ", t)         # device ids
    t = re.sub(r"\b(?:device|box|phone|mobile)\s*(?:id|number|no\.?)\s*\d+\b", " ", t)
    t = re.sub(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)", " ", t)     # phone numbers

    t = re.sub(r"(?<!\d)\d{1,2}:\d{2}(?!\d)", " ", t)                     # clock times
    t = re.sub(r"(?<!\d)\d{1,2}\s*(?:tarikh|tareekh|तारीख|तारखेला)", " ", t)  # dates

    utr = None
    found = re.search(r"(?<!\d)(\d{4}[\s-]?\d{4}[\s-]?\d{4})(?!\d)", t)
    if found:
        utr = re.sub(r"\D", "", found.group(1))
        t = t.replace(found.group(0), " ")

    last4 = None
    found = re.search(
        r"(?:utr|rrn|last\s*(?:4|four|char|chaar)|aakhri|akhri|ending|आखिरी|आख़िरी|शेवटचे)"
        r"(?:\s*(?:4|four|char|chaar|चार))?[^\d]{0,24}?(?<!\d)(\d(?:\s?\d){3})(?!\s?\d)",
        t,
    )
    if found:
        last4 = re.sub(r"\D", "", found.group(1))
        t = t[: found.start()] + " " + t[found.end():]

    t = re.sub(r"(?<![\w])-\d+(?:\.\d+)?", " ", t)                       # negative numbers
    t = _words_to_digits(t)
    t = re.sub(rf"(?<![\d.₹])(?:[1-5]?[0-9]|60)\s*{_COUNT_WORDS}(?![a-z])", " ", t)

    marked: list[int] = []
    bare: list[int] = []
    for m in re.finditer(r"\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?", t):
        paise = _to_paise(m.group(0))
        if paise is None or (m.start() and t[m.start() - 1] == "-"):
            continue
        before, after = t[max(0, m.start() - 8): m.start()], t[m.end(): m.end() + 14]
        is_marked = re.search(rf"{_MONEY_WORDS}\s*$", before) or re.match(rf"\s*{_MONEY_WORDS}", after)
        (marked if is_marked else bare).append(paise)
    # With an explicit money amount present, small stray numbers are ignored.
    amounts = list(dict.fromkeys(marked + [b for b in bare if not marked or b >= 100000]))

    if utr:
        return [Claim(amounts[0] if amounts else None, None, utr)]
    if not amounts:
        return [Claim(None, last4)]
    return [Claim(a, last4 if i == 0 else None) for i, a in enumerate(amounts[:3])]


def digits_only_reply(text: str) -> str | None:
    """A short answer such as '7741' or 'saat saat char ek' to the question 'which payment?'."""
    t = _clean(text)
    words = re.findall(r"[^\s,.!?;:।-]+", t)
    if not words or len(words) > 8:
        return None
    digits = ""
    for w in words:
        if w.isdigit():
            digits += w
        elif w in _UNITS and _UNITS[w] in range(1, 10):
            digits += str(int(_UNITS[w]))
        elif w in ("zero", "shunya", "शून्य"):
            digits += "0"
    return digits if len(digits) == 4 else None


def speaker_is_broken(text: str) -> bool:
    t = _clean(text)
    return bool(re.search(
        r"speaker\s*(?:is\s*)?(?:kharab|broken|toot|bigad|damaged|not working|dead)|स्पीकर\s*(?:खराब|बिघड|टूट)", t))


_MARATHI = r"आले|आला|आली|झाले|झाला|नाही|बोलला|बोलली|आहे|आहेत|वाजला|वाजले|सांगा|मिळाले|रुपये आल|शे(?![\u0900-\u097f])|\b(?:aale|zale|jhale|aahe|aahet|vajla|bolla|sanga|milale)\b"
_HINDI = r"आया|आए|आये|आई|गए|नहीं|है|हैं|हुए|हुआ|क्या|रुपए|भुगतान|बोला|\b(?:aaya|aaye|aya|aye|nahi|nahin|hai|hain|kya|bhai|bhaiya|rupaye|bola|hua|huye)\b"
_RELEVANT = r"\d|₹|पैस|रुप|पेमेंट|भुगतान|बॉक्स|साउंड|स्पीकर|स्कैन|\b(?:paisa|paise|rupay\w*|rupees?|payment|paid|box|soundbox|speaker|utr)\b"


def detect(text: str, speech_code: str | None = None, current: str = "hi") -> str:
    """Which language to answer in. The shop speaks Hindi or Marathi; it is never answered in English."""
    t = _clean(text)
    marathi, hindi = len(re.findall(_clean(_MARATHI), t)), len(re.findall(_clean(_HINDI), t))
    # "नाही"/"nahi" style words aside, whichever language shows more evidence wins.
    if marathi > hindi:
        return "mr"
    if hindi > marathi:
        return "hi"
    code = (speech_code or "")[:2].lower()
    if code in ("hi", "mr"):
        return code
    return current if current in ("hi", "mr") else "hi"


def is_payment_talk(text: str) -> bool:
    """Used by hands-free listening so that ordinary shop chatter is ignored."""
    t = _clean(text)
    return bool(re.search(_clean(_RELEVANT), t)) or any(c.amount_paise for c in parse(text))


def confirms_alarm(text: str) -> bool:
    """An explicit spoken order such as "haan, alarm bajao". A bare "haan" is not enough."""
    t = _clean(text)
    if re.search(_clean(r"नहीं|नाही|मत\b|नको|\b(?:nahi|nahin|no|mat|nako|dont)\b"), t):
        return False
    alarm = re.search(_clean(r"अलार्म|अलार्म|सायरन|\b(?:alarm|siren|sairan)\b"), t)
    order = re.search(_clean(r"बजाओ|बजा\s*दो|बजाइए|वाजवा|चालू|हाँ|हां|होय|\b(?:bajao|baja|bajado|vajva|chalu|haan|han|yes|hoy)\b"), t)
    return bool(alarm and order)



def care_reply(text: str) -> str | None:
    """The answer to "shall I send Paytm a complaint?": "send", "later" or None.

    Needs a clear verb. "box nahi bola" is not a "no", so a bare नहीं never counts.
    """
    t = _clean(text)
    if len(t.split()) > 8:
        return None
    later = re.search(_clean(r"बाद\s*में|अभी\s*नहीं|मत\s*भेज|नहीं\s*भेज|नंतर|नको|पाठवू\s*नका|\b(?:baad\s*mein?|later|abhi\s*nahi|mat\s*bhej\w*|nako|nantar)\b"), t)
    if later:
        return "later"
    send = re.search(_clean(r"भेजो|भेज\s*दो|भेज\s*दीजिए|भेजिए|पाठवा|पाठव|\b(?:bhejo|bhej\s*do|bhejiye|send|pathva)\b"), t)
    return "send" if send else None


def mentions_money(text: str) -> bool:
    """"1200 रुपये" is an amount; a bare "1200" right after "which one?" is the last four digits."""
    return bool(re.search(_clean(_MONEY_WORDS), _clean(text)))
