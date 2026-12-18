import json
import re
from functools import lru_cache
from pathlib import Path
from threading import Lock

from .media import cpu_threads
from .model_files import model_files
from .roman import URDU, WORDS, romanize

TRANSLATION_LOCK = Lock()
FIXED_TERMS = {value for value in WORDS.values() if value[:1].isupper()} - {
    "Jumma", "Jummay", "Peer", "Mangal", "Budh", "Jumeraat", "Hafta", "Itwaar",
}
WEEKDAYS = {"jumma": "friday", "jummay": "friday", "peer": "monday", "mangal": "tuesday",
            "budh": "wednesday", "jumeraat": "thursday", "hafta": "saturday", "itwaar": "sunday"}


@lru_cache(maxsize=1)
def translator():
    import ctranslate2
    import sentencepiece

    required = ["config.json", "model.bin", "source_vocabulary.json", "target_vocabulary.json",
                "src.spm.model", "tgt.spm.model"]
    path = model_files("value-productions/quickmt-ur-en-int8", required, required)
    source = sentencepiece.SentencePieceProcessor(model_file=str(Path(path) / "src.spm.model"))
    target = sentencepiece.SentencePieceProcessor(model_file=str(Path(path) / "tgt.spm.model"))
    return ctranslate2.Translator(path, device="cpu", compute_type="int8", intra_threads=cpu_threads()), source, target


def translate(texts, folder):
    needed = {text for text in texts if text and URDU.search(text)}
    if not needed:
        return {}
    path = folder / "english-v3.json"
    with TRANSLATION_LOCK:
        cache = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        missing = sorted(needed - cache.keys())
        if missing:
            model, source, target = translator()
            for offset in range(0, len(missing), 24):
                batch = missing[offset:offset + 24]
                tokens, lengths = [], []
                for text in batch:
                    encoded = source.encode(text, out_type=str)
                    groups = [encoded[i:i + 192] for i in range(0, len(encoded), 192)]
                    tokens.extend(groups)
                    lengths.append(len(groups))
                outputs = iter(model.translate_batch(tokens, beam_size=3, max_batch_size=24,
                                                     max_decoding_length=230, no_repeat_ngram_size=3))
                for text, length in zip(batch, lengths):
                    generated = " ".join(target.decode(next(outputs).hypotheses[0]) for _ in range(length)).strip()
                    cache[text] = checked_translation(text, generated)
            if not folder.is_dir():
                raise OSError("The meeting folder is unavailable.")
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            temporary.replace(path)
    return {text: cache[text] for text in needed}


def checked_translation(original, generated):
    roman = romanize(original)
    roman_words = set(re.findall(r"\b\w+\b", roman.casefold()))
    english_words = set(re.findall(r"\b\w+\b", generated.casefold()))
    anchors = {name.casefold() for name in FIXED_TERMS if name.casefold() in roman_words}
    anchors.update(WEEKDAYS[word] for word in roman_words & WEEKDAYS.keys())
    anchors.update(roman_words & {"frontend", "backend", "sqlite", "api", "ffmpeg"})
    numbers = re.findall(r"\d+", roman)
    if (not generated or URDU.search(generated) or not anchors <= english_words
            or numbers != re.findall(r"\d+", generated)):
        return f"[Translation needs review] {roman}"
    return generated


def translation_texts(data):
    if isinstance(data, list):
        for item in data:
            yield from translation_texts(item)
    if isinstance(data, dict):
        if "text" in data:
            yield data.get("original") or data["text"]
        for key, value in data.items():
            if key in {"title", "description", "assignee", "deadline_text", "start_text"} and isinstance(value, str):
                yield value
            if isinstance(value, (dict, list)):
                yield from translation_texts(value)


def present(data, policy, translations, participants=()):
    if isinstance(data, list):
        return [present(item, policy, translations, participants) for item in data]
    if not isinstance(data, dict):
        return data
    result = {key: present(value, policy, translations, participants) for key, value in data.items()}

    def render(value):
        if value is None or policy == "original":
            return value
        if policy == "en":
            return translations.get(value, value)
        return romanize(value, participants)

    if "text" in data:
        original = data.get("original") or data["text"]
        result["text"] = render(original) if policy in {"original", "en"} else data.get("roman") or render(data["text"])
    for key in ("title", "description", "assignee", "deadline_text", "start_text"):
        if key in data and isinstance(data[key], str):
            result[key] = render(data[key])
    if "title" in data and data.get("generated") and (data.get("evidence") or {}).get("original"):
        original = data["evidence"]["original"]
        if policy in {"original", "en"}:
            result["description"] = render(original)
            if original != data["evidence"]["text"]:
                result["title"] = render(original)
    if result.get("structured") and result["structured"].get("overview"):
        result["text"] = result["structured"]["overview"]
    elif result.get("structured") and result["structured"].get("quick"):
        result["text"] = " ".join(item["text"] for item in result["structured"]["quick"])
    return result


ROMAN_QUESTION = re.compile(r"\b(?:mein|kya|kab|kaam|kaun|kon|hoga|hogi|hai|mujhe|samjhao|liye|diya|poori)\b", re.I)


def question_language(question):
    return "roman" if URDU.search(question) or ROMAN_QUESTION.search(question) else "en"
