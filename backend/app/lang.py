"""Best-effort language tag for a transcript, for the per-turn badge in the glass box.

Script decides Tamil outright. Hindi and Marathi share Devanagari, so they are
separated by common function words. This is a display heuristic, not a
measurement: language figures for the dashboard come from labelled benchmark
clips, not from this function.
"""
import re

MARATHI = {
    "आहे", "आहेत", "नाही", "काय", "कसं", "कसे", "कशी", "मध्ये", "आणि", "करू", "करा", "झाला", "झाली", "झालं", "होतं", "होता",
    "चा", "ची", "चे", "च्या", "ला", "पण", "मी", "तुम्ही", "सांगा", "बघा", "आला", "आली", "का", "हवी", "हवा", "आता", "पुन्हा",
    "कुठे", "केलं", "करतोय", "सरकतोय", "नुसार", "फिरवा", "पाहा", "ते", "हे", "तो", "ती", "आधी", "नंतर", "थांबा",
}
HINDI = {
    "है", "हैं", "नहीं", "क्या", "कैसे", "में", "और", "करूँ", "करूं", "करें", "करो", "हुआ", "हुई", "था", "थी", "का", "की", "के",
    "को", "मैं", "आप", "बताओ", "बताइए", "गया", "गई", "रहा", "रही", "फिर", "यह", "वह", "पर", "से", "अब", "कहाँ", "किया",
    "रुको", "पहले", "बाद", "लिए", "हो", "कर", "दो", "दीजिए",
}
ROMAN_HINDI = {
    "hai", "hain", "kya", "nahi", "nahin", "karo", "karun", "mein", "ka", "ki", "ko", "kar", "raha", "rahi", "gaya", "gayi",
    "bhi", "aur", "pe", "par", "se", "ho", "phir", "fir", "yeh", "ye", "woh", "ruko", "batao", "bolo", "kaise", "kab", "abhi",
    "tha", "thi", "haan", "han", "ji", "ek", "teen", "char", "rakho", "pakka", "bana", "banao", "dijiye", "chahiye", "kitna",
    "kahan", "wala", "dekho", "theek", "thik", "accha", "lagao", "diya", "gaye", "hoga", "karna", "karni", "wapas",
}

_TOKEN = re.compile(r"[^\s,.;:!?।\-—\"'()]+")


def detect(text: str) -> str | None:
    """Returns 'hi', 'mr', 'ta', 'en' or 'hinglish'; None when there is nothing to go on."""
    tamil = sum(1 for c in text if "஀" <= c <= "௿")
    deva = sum(1 for c in text if "ऀ" <= c <= "ॿ")
    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    if tamil + deva + latin == 0:
        return None
    if tamil > deva and tamil > 0.25 * (tamil + latin):
        return "ta"

    tokens = _TOKEN.findall(text)
    if deva > 0 and deva >= 0.3 * (deva + latin):
        mr = sum(1 for t in tokens if t in MARATHI)
        hi = sum(1 for t in tokens if t in HINDI)
        return "mr" if mr > hi else "hi"

    # Mostly Latin script: English, or Hindi written in Latin letters.
    words = [t.lower() for t in tokens if t.isascii() and t.isalpha()]
    roman = sum(1 for w in words if w in ROMAN_HINDI)
    if deva > 0 or roman >= 2 or (roman == 1 and len(words) <= 5):
        return "hinglish"
    # A word or two with nothing to go on ("OK", "BRG-6205") says nothing about the language.
    return "en" if len(words) >= 3 else None
