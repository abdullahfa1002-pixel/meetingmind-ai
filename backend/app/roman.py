"""Meeting-oriented Urdu romanization. Existing Latin text is never transliterated."""
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

URDU = re.compile(r"[\u0621-\u063a\u0641-\u064a\u0671-\u06d3\u06fa-\u06fc]")
WORD = r"[\u0621-\u063a\u0641-\u065f\u0670-\u06d3\u06fa-\u06fc]+"
PHRASES = {
    "فرنٹ اینڈ": "frontend", "بیک اینڈ": "backend", "ڈیٹا بیس": "database",
    "ڈیٹا سیٹ": "dataset", "کریں گے": "karenge", "کرے گا": "karega", "کریں گی": "karengi",
    "ہو گی": "hogi", "ہو گا": "hoga", "ذمہ داری": "responsibility",
    "اگلی میٹنگ": "agli meeting", "طے کیا": "tay kiya", "فیصلہ کیا": "faisla kiya",
    "کر لینا": "kar lena", "کر دینی": "kar deni", "کر دوں گا": "kar dunga",
    "شروع کریں گے": "shuru karenge", "شروع کریں": "shuru karein", "رائے دیں": "raye dein",
}
WORDS = {
    "علی": "Ali", "احمد": "Ahmed", "حمزہ": "Hamza", "سارہ": "Sara", "حنا": "Hina",
    "محمد": "Muhammad", "زین": "Zain", "فاطمہ": "Fatima", "عائشہ": "Ayesha",
    "آج": "aaj", "کل": "kal", "پرسوں": "parson", "اب": "ab", "اگلے": "aglay",
    "جمعہ": "Jumma", "جمعے": "Jummay", "پیر": "Peer", "منگل": "Mangal", "بدھ": "Budh",
    "جمعرات": "Jumeraat", "ہفتہ": "Hafta", "اتوار": "Itwaar", "تک": "tak",
    "کام": "kaam", "باقی": "baqi", "ہم": "hum", "تم": "tum", "آپ": "aap",
    "میں": "mein", "یہ": "ye", "وہ": "woh", "اس": "is", "ان": "un", "نے": "ne",
    "کی": "ki", "کا": "ka", "کے": "ke", "کو": "ko", "سے": "se", "پر": "par",
    "اور": "aur", "پھر": "phir", "نہیں": "nahin", "ہاں": "haan", "اگر": "agar",
    "لیکن": "lekin", "تاکہ": "taake", "کیونکہ": "kyunke", "کےلیے": "ke liye", "لیے": "liye",
    "کیا": "kya", "کب": "kab", "کیسے": "kaise", "کون": "kaun", "سی": "si",
    "ہے": "hai", "ہیں": "hain", "تھا": "tha", "تھی": "thi", "تھے": "thay",
    "کر": "kar", "کرنا": "karna", "کرنی": "karni", "کرنے": "karne", "کرناہے": "karna hai",
    "کریں": "karein", "کرے": "kare", "گے": "ge", "گا": "ga", "گی": "gi",
    "ہوگی": "hogi", "ہوگا": "hoga", "شروع": "shuru", "ختم": "khatam", "لینا": "lena",
    "ہونا": "hona", "بنائیں": "banayein", "بنائے": "banaye", "بنانا": "banana",
    "مکمل": "complete", "تیار": "tayyar", "بھیج": "bhej", "بھیجنا": "bhejna",
    "دینا": "dena", "دی": "di", "لیا": "liya", "لیےگئے": "liye gaye",
    "میٹنگ": "meeting", "پروجیکٹ": "project", "ڈسکس": "discuss", "ڈیڈلائن": "deadline",
    "اسائنمنٹ": "assignment", "ٹاسک": "task", "اپلوڈ": "upload", "ٹیسٹ": "test",
    "ڈیش": "dash", "بورڈ": "board", "سافٹ": "soft", "ویئر": "ware",
    "مسئلہ": "masla", "مسائل": "masail", "حل": "hal", "تجویز": "tajweez",
    "ضروری": "zaroori", "اہم": "aham", "فوری": "fori", "فیصلہ": "faisla",
    "سوال": "sawal", "جواب": "jawab", "تفصیل": "tafseel", "بتائیں": "batayein",
    "وقت": "waqt", "بجے": "baje", "تاریخ": "tareekh", "دن": "din", "دوبارہ": "dobara",
    "کچھ": "kuch", "سب": "sab", "لوگ": "log", "ایک": "aik", "دو": "do", "تین": "teen",
    "پاکستان": "Pakistan", "زبان": "zabaan", "بات": "baat", "اچھی": "achi", "بہت": "bohat",
    "ساتھ": "saath", "معاملہ": "mamla", "ذمہ": "zimma", "ہمارا": "hamara", "اپنا": "apna",
    "ماحول": "mahaul", "آزادی": "azadi", "نظر": "nazar", "آتی": "aati",
    "الگ": "alag", "گیا": "gaya", "جو": "jo", "ہمارے": "hamare", "درمیان": "darmiyan",
    "مثال": "misaal", "مثالیں": "misaalein", "مطلب": "matlab", "تشریح": "tashreeh",
    "تعریف": "tareef", "تصور": "tasawwur", "سبق": "sabaq", "بنیادی": "bunyadi",
    "نتیجہ": "nateeja", "وضاحت": "wazahat", "موضوع": "mauzoo", "خلاصہ": "khulasa",
    "استاد": "ustaad", "طلبہ": "talaba", "لیکچر": "lecture", "امتحان": "imtihan",
}
LETTERS = {
    "ا":"a","آ":"aa","ب":"b","پ":"p","ت":"t","ٹ":"t","ث":"s","ج":"j","چ":"ch","ح":"h",
    "خ":"kh","د":"d","ڈ":"d","ذ":"z","ر":"r","ڑ":"r","ز":"z","ژ":"zh","س":"s","ش":"sh",
    "ص":"s","ض":"z","ط":"t","ظ":"z","ع":"a","غ":"gh","ف":"f","ق":"q","ک":"k","گ":"g",
    "ل":"l","م":"m","ن":"n","ں":"n","و":"o","ہ":"h","ھ":"h","ی":"i","ے":"e","ء":"",
    "ؤ":"o","ئ":"i","َ":"a","ِ":"i","ُ":"u","ّ":"","ْ":"","ٰ":"a","ۃ":"t","أ":"a","إ":"i",
}
NORMALIZE = str.maketrans({"ك": "ک", "ي": "ی", "ى": "ی", "ه": "ہ", "ۀ": "ہ", "ـ": ""})
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩،۔؟؛", "01234567890123456789,.?;")


@lru_cache(maxsize=1)
def lexicon():
    path = Path(__file__).with_name("data") / "dakshina-ur.tsv"
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as handle:
        return dict(line.rstrip("\n").split("\t", maxsplit=1) for line in handle)


@lru_cache(maxsize=1024)
def approximate(word):
    if word in WORDS:
        return WORDS[word]
    if known := lexicon().get(word):
        return known
    letters = [LETTERS.get(char, "") for char in word]
    if word.startswith("و"):
        letters[0] = "w"
    if word.startswith("ی"):
        letters[0] = "y"
    rendered = "".join(letters)
    # Vowels are usually unwritten. A conservative initial vowel helps pronounce unknown clusters.
    if len(word) > 2 and not re.search("[aeiou]", rendered) and letters[0]:
        rendered = letters[0] + "a" + "".join(letters[1:])
    return rendered or "[unclear]"


def romanize(text, participants=()):
    if not URDU.search(text):
        return text.translate(DIGITS)
    text = unicodedata.normalize("NFC", text).translate(NORMALIZE).translate(DIGITS)
    aliases = {}
    for name in participants:
        normalized = name.translate(NORMALIZE)
        if URDU.search(normalized):
            aliases[normalized] = " ".join(approximate(part).capitalize() for part in normalized.split())
        else:
            for source, common in WORDS.items():
                if common.casefold() == normalized.casefold():
                    aliases[source] = name
    phrases = {**PHRASES, **aliases}
    alternatives = [re.escape(key) for key in sorted(phrases, key=len, reverse=True)]
    matches = re.finditer(r"(?<!\w)(?:" + "|".join(alternatives) + r")(?!\w)|" + WORD, text)
    parts = []
    end = 0
    for match in matches:
        prefix = text[end:match.start()]
        word = match[0]
        # "kya" is the question word. After an object or an explicit subject marker it can mean "kiya".
        converted = phrases.get(word) or approximate(word)
        if word == "کیا" and re.search(r"(?:نے|کام|یہ)\s*$", text[:match.start()]):
            converted = "kiya"
        if not text[:match.start()].strip() or re.search(r"[.!?]\s*$", prefix):
            converted = converted[:1].upper() + converted[1:]
        parts.extend((prefix, converted))
        end = match.end()
    return "".join(parts) + text[end:]
