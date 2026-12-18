import json
import hashlib
import logging
import re
from functools import lru_cache
from time import perf_counter

from .analysis import seq2seq
from .language import question_language
from .media import cpu_threads
from .model_files import model_files
from .roman import romanize


@lru_cache(maxsize=1)
def encoder():
    import torch
    from sentence_transformers import SentenceTransformer

    path = model_files(
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        ["*.json", "*.model", "model.safetensors"],
        ["modules.json", "model.safetensors", "tokenizer.json", "1_Pooling/config.json"],
    )
    torch.set_num_threads(cpu_threads())
    return SentenceTransformer(path, device="cpu")


def chunks(segments):
    # Keep evidence small enough for the embedding model and retain its originating segment.
    return [
        passage(segment, " ".join(words[offset:offset + 48]))
        for segment in segments
        for words in [segment["text"].split()]
        for offset in range(0, len(words), 48)
    ]


def passage(segment, original):
    return dict(segment_id=segment["id"], start=segment["start"], end=segment["end"],
                text=romanize(original), original=original, uncertain=bool(segment.get("uncertain")))


def index_key(segments):
    raw = [(item["id"], item["text"], item["start"], item["end"], item.get("uncertain")) for item in segments]
    return hashlib.sha256(json.dumps(["dual-v2", raw], ensure_ascii=False).encode()).hexdigest()


def build(path, segments):
    import faiss

    original = chunks(segments)
    samples = [(item["text"], item) for item in original]
    samples.extend((item["original"], item) for item in original if item["original"] != item["text"])
    started = perf_counter()
    model = encoder()
    loaded = perf_counter()
    vectors = model.encode([text for text, _ in samples], normalize_embeddings=True, batch_size=32)
    embedded = perf_counter()
    logging.getLogger(__name__).info("meeting=%s embedding_model_load=%.3f embedding_generation=%.3f",
                                     path.name, loaded - started, embedded - loaded)
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    # Serialize in Python for Windows paths containing non-ASCII characters.
    (path / "transcript.faiss").write_bytes(faiss.serialize_index(index).tobytes())
    (path / "evidence.json").write_text(json.dumps([item for _, item in samples], ensure_ascii=False), encoding="utf-8")
    (path / "index-key").write_text(index_key(segments), encoding="ascii")
    return {"embedding_model_load": round(loaded - started, 3),
            "embedding_generation": round(embedded - loaded, 3),
            "embedding_index_write": round(perf_counter() - embedded, 3)}


def retrieve(path, question):
    import faiss
    import numpy as np

    evidence = json.loads((path / "evidence.json").read_text(encoding="utf-8"))
    index = faiss.deserialize_index(np.frombuffer((path / "transcript.faiss").read_bytes(), dtype=np.uint8))
    scores, positions = index.search(encoder().encode([question], normalize_embeddings=True), min(10, index.ntotal))
    selected = {}
    for score, position in zip(scores[0], positions[0]):
        if score >= 0.38:
            item = evidence[int(position)]
            selected.setdefault((item["segment_id"], item["text"]), item)
    return list(selected.values())[:5]


def ensure_index(path, segments):
    started = perf_counter()
    key = path / "index-key"
    if not key.is_file() or key.read_text(encoding="ascii") != index_key(segments) or not (
        (path / "transcript.faiss").is_file() and (path / "evidence.json").is_file()
    ):
        stages = build(path, segments) or {}
        logging.getLogger(__name__).info("meeting=%s stage=embeddings_and_index seconds=%.3f",
                                         path.name, perf_counter() - started)
        return {**stages, "embedding_index": round(perf_counter() - started, 3)}
    return {}


ALIASES = {
    "when": "when", "kab": "when", "date": "when", "ko": "ko", "start": "start", "shuru": "start",
    "task": "task", "tasks": "task", "kaam": "task", "assigned": "task", "assignment": "task",
    "decision": "decision", "decisions": "decision", "faisla": "decision", "faislay": "decision",
    "problem": "problem", "problems": "problem", "issue": "problem", "issues": "problem",
    "masla": "problem", "masail": "problem", "discussion": "discuss", "discussed": "discuss",
    "aglay": "next", "agli": "next", "meeting": "meeting", "mulaqat": "meeting",
}
IGNORE = set("what when who was were did the this about which is are how will can to for on in at he she they "
             "mujhe poori detail mein kya kab diya dya ko se kon kaun ka ki ke hai hoga hogi liye gaye gaya "
             "were raised main pls please explain batao samjhao".split())


def terms(text):
    return {ALIASES.get(word, word) for word in re.findall(r"\w+", romanize(text).casefold()) if word not in IGNORE}


def structured_evidence(question, summary, tasks, decisions):
    normalized = terms(question)
    important = normalized - {"meeting", "next", "task", "start", "decision", "problem", "discuss", "question", "questions"}
    if {"next", "meeting"} <= normalized:
        return summary.get("next_meeting", [])
    if "decision" in normalized and not important:
        return decisions
    if "task" in normalized or "start" in normalized:
        def matches(task):
            sample = terms(" ".join(value for value in (task.title, task.assignee) if value))
            return (not important or important <= sample) and ("start" not in normalized or bool(task.start_text or task.start_date))

        return [task.evidence for task in tasks if task.evidence and matches(task)]
    if "problem" in normalized and not important:
        return summary.get("problems", [])
    if {"question", "questions"} & normalized and not important:
        return summary.get("questions", [])
    if normalized <= {"meeting", "discuss"} and normalized or "poori meeting" in question.casefold():
        return summary.get("discussion" if "poori" in question.casefold() else "quick", [])
    return None


def answer(path, question, assistant, demo_evidence=None, grounded=None, reply_language=None):
    roman = (reply_language or question_language(question)) == "roman"
    if grounded is not None:
        evidence = grounded
    elif demo_evidence is None:
        evidence = retrieve(path, question)
    else:
        ignored = {"what", "when", "who", "was", "were", "did", "the", "this", "about", "meeting"}
        query = set(re.findall(r"\w+", question.casefold())) - ignored
        ranked = [(len(query & set(re.findall(r"\w+", item["text"].casefold()))), item)
                  for item in demo_evidence]
        evidence = [item for score, item in sorted(ranked, key=lambda pair: -pair[0]) if score][:3]
    if not evidence:
        return ("Transcript mein is baat ka zikr nahin mila." if roman else
                "I couldn't find that information in the transcript."), [], "No matching evidence"

    if assistant == "flan-t5-small" and demo_evidence is None and grounded is None and not roman:
        try:
            quote, item = select_quote(question, evidence)
            if quote:
                return quote, [item], "FLAN-T5 · verified quote"
        except (ImportError, OSError, RuntimeError) as error:
            logging.getLogger(__name__).warning("Local quote generation unavailable: %s", type(error).__name__)
            return "The quote model is unavailable. Related excerpts from this meeting:", evidence[:3], "Extractive · model unavailable"
    mode = ("Structured · transcript evidence" if grounded is not None else
            "Demo · keyword excerpts" if demo_evidence is not None else "Extractive · semantic matches")
    return ("Meeting mein yeh baat hui." if roman else "Related excerpts from this meeting:"), (
        evidence if grounded is not None else evidence[:3]), mode


def select_quote(question, evidence):
    import torch

    tokenizer, model = seq2seq("google/flan-t5-small")
    for item in evidence:
        encoded = tokenizer(
            f"Answer the question with a verbatim excerpt from the passage. "
            f"Question: {question}\nPassage: {item['text']}",
            return_tensors="pt", max_length=512, truncation=True,
        )
        with torch.inference_mode():
            output = model.generate(**encoded, max_new_tokens=64)
        quote = tokenizer.decode(output[0], skip_special_tokens=True).strip()
        if len(quote) >= 4 and quote.casefold() in item["text"].casefold():
            return quote, item
    return None, None
