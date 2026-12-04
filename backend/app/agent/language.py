"""Which language the employee just spoke, so the agent answers in it.

The voice model drifts: once it has spoken Hindi it tends to stay in Hindi when a worker
switches to Marathi, and the other way round. Tool results carry this hint
("reply_language"), detected in code from the live transcript, so every read-back is
spoken in the worker's own language. Word lists, not a model: instant and predictable.
"""

import re

# Words that only one of the two languages uses (in Devanagari, as Gemini transcribes them).
MARATHI = {
    "आहे", "आहेत", "आहेस", "किती", "करा", "द्या", "पाठवा", "पाठव", "पाठवू", "आला", "आली", "आले",
    "झालं", "झाला", "झाली", "झाले", "नाही", "होय", "हो", "कडून", "साठी", "मिळाले", "मिळाला", "मिळाली", "शिल्लक",
    "काय", "कसा", "कशी", "कोणता", "कोणती", "मला", "तुम्ही", "उद्या", "बॅग", "टाका", "सांगा", "बघा",
    "थांबा", "पुरे", "चालेल", "बरोबर", "ते", "हे", "आणि", "पण", "म्हणून", "दराने",
}
HINDI = {
    "है", "हैं", "था", "थे", "कितना", "कितने", "कितनी", "करो", "करना", "दो", "गया", "गई", "गए", "रहा", "रहे", "रही", "दीजिए", "भेजो", "भेज", "भेजना",
    "आया", "आई", "आए", "हुआ", "हुई", "हुए", "नहीं", "हाँ", "हां", "से", "के", "को", "में", "बचा", "बचे", "क्या",
    "कैसा", "कौन", "मुझे", "आप", "और", "लेकिन", "रुको", "बस", "बताओ", "बताइए", "चाहिए", "वाला", "वाले",
}
# Romanised (Latin script) speech.
MARATHI_LATIN = {"aahe", "ahe", "aahet", "kiti", "kara", "dya", "pathva", "pathwa", "pathvu", "aala", "ala", "aali",
                 "zala", "jhala", "zaala", "nahi", "hoy", "kadun", "sathi", "milale", "shillak", "kay", "sanga",
                 "thamba", "chalel", "barobar"}
HINDI_LATIN = {"hai", "hain", "tha", "kitna", "kitne", "kitni", "karo", "kar", "bhejo", "bhej", "aaya", "aayi",
               "hua", "nahin", "haan", "se", "ke", "ka", "ki", "ko", "mein", "bacha", "kya", "batao", "bolo",
               "ruko", "bas", "chahiye", "wala", "karna", "dena", "lena", "abhi", "aaj"}
ENGLISH = {"the", "of", "to", "is", "are", "how", "much", "many", "what", "please", "send", "dispatch", "from",
           "stock", "order", "cartons", "bags", "received", "payment", "yes", "no", "stop", "that's", "enough", "and",
           "for", "today", "profit", "show", "tell", "me", "with", "cash", "rupees", "left", "have", "we", "a"}

_WORD = re.compile(r"[ऀ-ॿ]+|[A-Za-z']+")


def detect(text: str | None) -> str | None:
    """Marathi, Hindi, Hinglish or English for what was said; None when unsure
    (a lone "ok" or a number tells us nothing, so the agent keeps its current language)."""
    words = _WORD.findall((text or "").lower())
    if not words:
        return None
    deva = [w for w in words if "ऀ" <= w[0] <= "ॿ"]
    latin = [w for w in words if w[0].isascii()]
    mr = sum(w in MARATHI for w in deva) + sum(w in MARATHI_LATIN for w in latin)
    # Marathi place/case endings: पुण्याला, साखरेचा, तांदळाची, मालाच्या.
    mr += sum(1 for w in deva if len(w) > 3 and w.endswith(("्याला", "ाला", "ेला", "चा", "ची", "चे", "च्या")))
    hi = sum(w in HINDI for w in deva) + sum(w in HINDI_LATIN for w in latin)
    en = sum(w in ENGLISH for w in latin)
    if mr > hi and mr >= 1:
        return "Marathi"
    if deva and hi >= 1:
        return "Hindi"
    if hi >= 1:  # Hindi words in Latin script, usually mixed with English nouns
        return "Hinglish"
    if en >= 2 and en > hi:
        return "English"
    return None
