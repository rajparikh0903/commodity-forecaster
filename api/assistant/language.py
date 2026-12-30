"""Recognises Hindi, Gujarati and Hinglish, and turns the words that matter into English ones.

Answers are in simple English. A fixed line in the visitor's language says so.
The lines need the owner's approval, because no test can tell whether they read naturally.
"""
import re
import unicodedata

LINES = {
    "hindi": {"lang": "hi", "text": "जवाब आसान अंग्रेज़ी में है।"},
    "gujarati": {"lang": "gu", "text": "જવાબ સરળ અંગ્રેજીમાં છે."},
    # any other writing system
    "other": {"lang": "en", "text": "I can read English, Hindi and Gujarati, and I answer in simple English."},
    "hinglish": {"lang": "hi-Latn", "text": "Jawab simple English mein hai."},
}

# Longer phrases come first, so "सबसे बड़ी" is replaced before "बड़ी" could be. English words have spaces around them.
HINDI = [
    ("सबसे बड़", "biggest"), ("सबसे छोट", "smallest"), ("सबसे खराब", "worst"), ("सबसे अच्छ", "best"), ("सबसे सही", "most accurate"),
    ("आखिरी", "last"), ("पिछल", "last"), ("अगले हफ्ते", "next week"), ("अगले सप्ताह", "next week"), ("अगले महीने", "next month"), ("अगले साल", "next year"),
    ("भविष्यवाणी", "forecast"), ("पूर्वानुमान", "forecast"), ("अनुमान", "forecast"), ("फोरकास्ट", "forecast"), ("मॉडल", "model"), ("मोडल", "model"),
    ("गलती", "miss"), ("गलत", "wrong"), ("सही", "accurate"), ("सटीक", "accurate"), ("भरोसा", "reliable"), ("अच्छ", "good"),
    ("अलार्म", "alarm"), ("चेतावनी", "alarm"), ("समस्या", "problem"), ("दिक्कत", "problem"), ("ड्रिफ्ट", "drift"),
    ("रीट्रेन", "retrain"), ("ट्रेन", "retrain"), ("सोना", "gold"), ("सोने", "gold"), ("गोल्ड", "gold"), ("चांदी", "silver"), ("चाँदी", "silver"),
    ("कीमत", "price"), ("भाव", "price"), ("दाम", "price"), ("खरीद", "buy"), ("बेच", "sell"), ("निवेश", "invest"), ("पैसा", "money"), ("पैसे", "money"),
    ("क्यों", "why"), ("कब", "when"), ("कितन", "how"), ("कैसे", "how"), ("क्या", "what"), ("मतलब", "mean"), ("आज", "today"), ("बढ़", "rise"), ("गिर", "fall"), ("किस्मत", "luck"),
]
GUJARATI = [
    ("સૌથી મોટ", "biggest"), ("સૌથી નાન", "smallest"), ("સૌથી ખરાબ", "worst"), ("સૌથી સાર", "best"), ("છેલ્લ", "last"),
    ("આવતા અઠવાડિય", "next week"), ("આવતા મહિન", "next month"), ("આવતા વર્ષ", "next year"), ("આગાહી", "forecast"), ("અનુમાન", "forecast"), ("ફોરકાસ્ટ", "forecast"),
    ("મોડેલ", "model"), ("મોડલ", "model"), ("મૉડલ", "model"), ("ભૂલ", "miss"), ("ખોટ", "wrong"), ("સાચ", "accurate"), ("સચોટ", "accurate"), ("ભરોસ", "reliable"), ("સાર", "good"),
    ("એલાર્મ", "alarm"), ("અલાર્મ", "alarm"), ("ચેતવણી", "alarm"), ("સમસ્યા", "problem"), ("ડ્રિફ્ટ", "drift"), ("ટ્રેન", "retrain"),
    ("સોન", "gold"), ("ગોલ્ડ", "gold"), ("ચાંદી", "silver"), ("ભાવ", "price"), ("કિંમત", "price"), ("ખરીદ", "buy"), ("વેચ", "sell"), ("રોકાણ", "invest"), ("પૈસા", "money"),
    ("કેમ", "why"), ("શા માટે", "why"), ("ક્યારે", "when"), ("કેટલ", "how"), ("કેવી રીતે", "how"), ("શું", "what"), ("મતલબ", "mean"), ("અર્થ", "mean"), ("આજ", "today"), ("વધ", "rise"), ("ઘટ", "fall"), ("નસીબ", "luck"),
]
HINGLISH = {
    "sabse bad[ai]": "biggest", "sabse chh?ot[ai]": "smallest", "sabse kharab": "worst", "sabse ach?ch?h?[ai]": "best",
    "agle (?:hafte|week)": "next week", "agle (?:mahine|month)": "next month", "agle (?:saal|year)": "next year",
    "pichh?l[aei]|aa?khri": "last", "bhavishyavani|anumaan": "forecast", "galti": "miss", "galat|ghalat": "wrong", "sah?ii?": "accurate", "bharosa|bharose": "reliable",
    "ach?ch?h[aei]": "good", "kharab": "bad", "dikkat|gadbad": "problem", "son[ae]": "gold", "chaa?ndi": "silver", "bhaa?v|ki?mat|keemat|daam": "price",
    "kharid\\w*|khareed\\w*|lena chahiye": "buy", "bech\\w*": "sell", "nivesh": "invest", "pais[ae]": "money",
    "kyu?n?|kyon": "why", "kab": "when", "kitn[aei]|kaise|kaisa": "how", "kya": "what", "matlab": "mean", "aa?j": "today", "badh\\w*": "rise", "gir\\w*": "fall", "kismat": "luck",
}
# words that only make sense in Hinglish; two of them, or one with a question word, decide the language
MARKERS = re.compile(r"\b(hai|hain|hoga|hogi|tha|thi|ka|ki|ke|ko|mein|kya|kyu|kyun|kyon|kab|kitna|kitni|kitne|kaise|kaisa|nahi|sona|sone|bhav|bhaav|"
                     r"aaj|kal|sahi|galat|acha|accha|achha|mera|mujhe|karna|chahiye|agle|pichhle|pichle|sabse|batao|matlab)\b")


def clean(text):
    """Small letters, plain quotes and single spaces."""
    text = unicodedata.normalize("NFKC", text).lower().replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", text).strip()


def in_script(text, first, last):
    return any(first <= ch <= last for ch in text)


def replace_all(text, pairs):
    for word, english in pairs:
        text = text.replace(unicodedata.normalize("NFKC", word), f" {english} ")
    return clean(text)


def read(question):
    """The language, or None for English, and the text with its key words in English."""
    text = clean(question)
    if in_script(text, "\u0900", "\u097f"):
        return "hindi", replace_all(text, HINDI)
    if in_script(text, "\u0a80", "\u0aff"):
        return "gujarati", replace_all(text, GUJARATI)
    if len(set(MARKERS.findall(text))) >= 2:
        for pattern, english in HINGLISH.items():
            text = re.sub(rf"\b(?:{pattern})\b", english, text)
        return "hinglish", text
    if any(ch.isalpha() and "LATIN" not in unicodedata.name(ch, "LATIN") for ch in text):
        return "other", text
    return None, text
