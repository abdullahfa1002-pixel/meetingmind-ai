import re
from datetime import datetime, time, timedelta
from functools import lru_cache

import dateparser

from .model_files import model_files
from . import concepts
from .roman import romanize

DEADLINE = re.compile(
    r"\b(?:by|before|due(?:\s+on)?)\s+((?:next\s+)?(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)(?:\s+at\s+\d{1,2}(?::\d{2})?(?:\s*[ap]m)?)?|tomorrow|today|in \d+ (?:days?|weeks?)|\d{4}-\d{2}-\d{2}|(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}(?:,? \d{4})?)\b",
    re.I,
)
ASSIGNMENT = re.compile(
    r"^(?P<person>[\w'-]+(?: [\w'-]+){0,2})\s+(?:will|must|needs to|is responsible for)\s+(?P<work>.+)$",
    re.I,
)
GROUP = re.compile(r"^(?:we need to|we should|action item\s*:)\s*(.+)$", re.I)
OUTCOME = re.compile(r"\b(?:we decided|we agreed|we approved|the decision is|we selected|طے کیا|فیصلہ کیا)\b", re.I)
OPEN = re.compile(r"\b(?:still open|unresolved|need to find out|remains unclear|open question)\b", re.I)
NEXT = re.compile(r"\b(?:next meeting|next check-in|agli meeting|اگلی میٹنگ)\b", re.I)
ROMAN_DAYS = {
    "peer": "Monday", "pir": "Monday", "mangal": "Tuesday", "budh": "Wednesday",
    "jumeraat": "Thursday", "jumerat": "Thursday", "jumma": "Friday", "jummay": "Friday",
    "hafta": "Saturday", "itwaar": "Sunday", "itwar": "Sunday", "aaj": "today",
}
DATE_EXPRESSION = (
    r"(?:(?:next|aglay)\s+)?(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|"
    + "|".join(ROMAN_DAYS) + r"|kal|parson|today|tomorrow|\d{4}-\d{2}-\d{2})"
)
ROMAN_DUE = re.compile(rf"\b({DATE_EXPRESSION})\s+tak\b", re.I)
START = re.compile(rf"\b(?:({DATE_EXPRESSION})\s+se|(?:start(?:ing)?|begin(?:ning)?)\s+(?:on\s+)?({DATE_EXPRESSION}))\b", re.I)
ROMAN_TASK = re.compile(
    r"\b(?:kar\s+lena|kar\s+dena|kar(?:na|ni|ne)\s+(?:hai|hain)|"
    r"kar\s+deni\s+hai|shuru\s+karenge|start\s+karenge|kar\s+dunga|kar\s+dungi)\b", re.I
)
ROMAN_OWNER = re.compile(r"\b(?:responsibility|zimmedari)\s+([\w'-]+(?: [\w'-]+)?)\s+ki\s+hogi\b", re.I)
CONFIRMED = re.compile(r"\b(?:faisla (?:kiya|hua)|tay kiya|tay hua|manzoor kiya)\b", re.I)
ROMAN_OPEN = re.compile(r"\b(?:abhi tak|hal nahin|hal nahi|khula sawal|abhi baqi)\b", re.I)
PROPOSED = re.compile(r"\b(?:we should|we could|maybe|could we|proposal|tajweez|shayad)\b", re.I)


def normalize_deadline(expression, reference):
    if not expression:
        return None
    cleaned = re.sub(r"^(?:next|aglay)\s+", "", expression, flags=re.I)
    if cleaned.casefold() == "kal":
        return reference + timedelta(days=1) if expression.casefold() == "kal" else None
    if cleaned.casefold() == "parson":
        return None
    cleaned = ROMAN_DAYS.get(cleaned.casefold(), cleaned)
    parsed = dateparser.parse(cleaned, languages=["en"], settings={
        "RELATIVE_BASE": datetime.combine(reference, time()),
        "PREFER_DATES_FROM": "future",
    })
    if parsed and expression.lower().startswith(("next ", "aglay ")) and parsed.date() <= reference:
        parsed += timedelta(days=7)
    return parsed.date() if parsed else None


def sentences(segments, participants=()):
    for segment in segments:
        for sentence in re.split(r"(?<=[.?!؟۔])\s+", segment["text"]):
            if sentence.strip():
                yield {
                    "segment_id": segment["id"], "start": segment["start"],
                    "end": segment["end"], "text": (romanize(sentence.strip(), participants)
                        if segment.get("source_language") in {"ur", "mixed", None} else sentence.strip()),
                    "original": sentence.strip(), "ordinal": segment.get("ordinal", segment["id"]),
                    "uncertain": bool(segment.get("uncertain")),
                }


def extract(segments, participants, reference, outcomes_stage=lambda: None, metrics=None, evidence=None, meeting=True):
    from time import perf_counter

    evidence = list(sentences(segments, participants)) if evidence is None else evidence
    started = perf_counter()
    tasks, decisions, questions, next_meeting = [], [], [], []
    seen = set()
    names = {name.casefold(): name for name in participants}
    ranked = concepts.rank(evidence, excluded=names)
    if metrics is not None:
        metrics["keywords"] = round(perf_counter() - started, 3)
    started = perf_counter()
    names.update({romanize(name).casefold(): romanize(name) for name in participants})
    for source in evidence if meeting else ():
        text = source["text"]
        assignment = ASSIGNMENT.fullmatch(text)
        group = GROUP.fullmatch(text)
        owner = ROMAN_OWNER.search(text)
        roman_task = ROMAN_TASK.search(text)
        if text.endswith(("?", "؟")) or NEXT.search(text) or PROPOSED.search(text) or not (
            assignment or group or owner or roman_task
        ):
            continue
        person = assignment["person"] if assignment else owner[1] if owner else ""
        work = assignment["work"] if assignment else group[1] if group else text
        if roman_task and not person:
            person = next((name for name in sorted(names, key=len, reverse=True)
                           if re.match(re.escape(name) + r"\b", text, re.I)), "")
            if not person and re.search(r"\b(?:ye|yeh|tum|aap)\b", text, re.I):
                first = text.split()[0].strip(",")
                if first[:1].isupper() and first.casefold() not in {"aaj", "kal", "ye", "yeh", "aap", "tum"}:
                    person = first
        deadline = DEADLINE.search(work) or ROMAN_DUE.search(work)
        start = START.search(work)
        title = (work[:deadline.start()] if deadline and deadline.re is DEADLINE else work).strip(" ,;:.")
        if not title:
            continue
        assignee = names.get(person.casefold())
        # A syntactically explicit assignee must look like a name. Pronouns remain unassigned.
        explicit_name = person and all(part[:1].isupper() and part.casefold() not in concepts.STOP
                                       for part in person.split())
        if not assignee and (explicit_name or owner):
            assignee = person
        expression = deadline[1] if deadline else None
        start_expression = next((value for value in start.groups() if value), None) if start else None
        fingerprint = (title.casefold(), assignee, expression, start_expression)
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        tasks.append(dict(title=title[:160], description=text, assignee=assignee,
                          deadline_text=expression, start_text=start_expression,
                          priority="High" if re.search(r"\b(?:high priority|urgent|fori)\b", text, re.I)
                          else "Low" if re.search(r"\b(?:low priority)\b", text, re.I) else "Normal",
                          status="Pending", evidence=source, generated=True))
    if metrics is not None:
        metrics["action_extraction"] = round(perf_counter() - started, 3)
    outcomes_stage()
    for task in tasks:
        task["deadline"] = normalize_deadline(task["deadline_text"], reference)
        task["start_date"] = normalize_deadline(task["start_text"], reference)
    for source in evidence:
        text = source["text"]
        if meeting and (OUTCOME.search(text) or CONFIRMED.search(text)) and not PROPOSED.search(text) and not text.endswith("?"):
            decisions.append(source)
        if text.endswith(("?", "؟")) or OPEN.search(text) or ROMAN_OPEN.search(text):
            questions.append(source)
        if meeting and NEXT.search(text):
            next_meeting.append(source)
    keywords = [{key: item[key] for key in ("term", "count")} for item in ranked]
    highlights = [item["evidence"] for item in ranked[:5]]
    return tasks, decisions, keywords, questions, next_meeting, highlights


@lru_cache(maxsize=2)
def seq2seq(model_name):
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    weight = "model.safetensors"
    path = model_files(model_name, ["*.json", "*.txt", "*.model", weight], ["config.json", weight])
    tokenizer = AutoTokenizer.from_pretrained(path)
    model = AutoModelForSeq2SeqLM.from_pretrained(path)
    return tokenizer, model.eval()
