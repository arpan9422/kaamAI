"""Server-side check that the employee actually said yes. The model decides to
call confirm_action; this code decides whether the transcript backs it up."""

import re

AFFIRMATIVE = {
    # English / Hinglish
    "yes", "yeah", "yep", "yup", "ok", "okay", "confirm", "confirmed", "sure", "done",
    "haan", "han", "haa", "ha", "haanji", "hanji", "ji", "theek", "thik", "thick",
    "bilkul", "chalega", "karo", "kardo", "sahi", "go",
    # Marathi (Latin)
    "ho", "hoy", "chalel", "barobar", "kara",
    # Devanagari
    "हाँ", "हां", "हा", "जी", "हाँजी", "ठीक", "बिलकुल", "बिल्कुल", "करो", "चलेगा", "सही",
    "होय", "हो", "चालेल", "बरोबर", "करा", "ओके", "कन्फर्म", "यस",
}
AFFIRMATIVE_PHRASES = ["kar do", "kar dijiye", "go ahead", "कर दो", "कर दीजिए", "करून टाका"]

NEGATIVE = {
    "no", "nope", "nahi", "nahin", "nai", "mat", "cancel", "ruko", "wait", "stop", "galat",
    "nako", "nahi", "thamba",
    "नहीं", "नही", "मत", "रुको", "गलत", "नको", "नाही", "थांबा", "कैंसल",
}

_TOKEN = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)


def is_affirmative(utterance: str) -> bool:
    text = utterance.lower().strip()
    if not text:
        return False
    tokens = set(_TOKEN.findall(text))
    if tokens & NEGATIVE:
        return False
    return bool(tokens & AFFIRMATIVE) or any(p in text for p in AFFIRMATIVE_PHRASES)
