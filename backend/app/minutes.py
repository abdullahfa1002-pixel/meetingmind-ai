"""Source-linked summaries with chronological coverage and no generative loss."""
import re
from collections import Counter
from . import concepts

TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)
AGENDA = re.compile(r"\b(?:agenda|aaj hum|today we(?: will)? discuss)\b", re.I)
PROBLEMS = re.compile(r"\b(?:problems?|issues?|risks?|block(?:ed|ers?)|masla|masail|challenges?|errors?|problematic)\b", re.I)
SOLUTIONS = re.compile(r"\b(?:solution|propos(?:e|al|ed)|tajweez|hal|workaround|we could)\b", re.I)
CONCLUSIONS = re.compile(r"\b(?:in conclusion|to conclude|in summary|khulasa|nateeja|final decision)\b", re.I)
LECTURE = re.compile(
    r"\b(?:today.s lecture|in this lecture|in this class|students?|syllabus|curriculum|course material|"
    r"midterm|exam|quiz|teacher|professor|parh(?:enge|te hain)|parhai|definition|define|is defined as|"
    r"ka matlab|what (?:is|are)|for example|misal|misaal|samajh)\b", re.I)
MEETING = re.compile(
    r"\b(?:agenda|action items?|follow[- ]up|next meeting|we decided|we agreed|"
    r"will (?:finish|prepare|implement|deliver|review|send|publish)|meeting minutes|"
    r"deadline|owner|assigned|zimmedari|kaam.*?tak|kar lena|kar dena)\b", re.I)
DEFINITION = re.compile(
    r"\b(?:is defined as|refers to|the term|(?:simply|basically) means|means that|"
    r"ka matlab|ki definition|ki tareef|kehte hain|ko kehte|definition of|(?:the term|this term) describes)\b", re.I)
DEFINITION_QUESTION = re.compile(r"\b(?:what (?:is|are)|(?:kya|kia) (?:hai|hain|hota)|ka matlab kya)\b", re.I)
EXAMPLE = re.compile(r"\b(?:for (?:an )?example|for instance|such as|suppose|imagine|let.s say|"
                     r"misal|misaal|misal ke taur|farz kar|maan lo|let.s assume)\b", re.I)
SCENARIO = re.compile(r"\b(?:if .+(?:then|you will|can)|agar .+(?:toh?|phir))\b", re.I)
EXPLANATION = re.compile(r"\b(?:because|therefore|the reason|so that|depends on|works by|kyunke|is liye|isliye|"
                         r"jis ki wajah|ka maqsad|iska matlab|isi wajah|agar.+?toh?)\b", re.I)
TAKEAWAY = re.compile(r"\b(?:important|remember|key takeaway|yaad rakh|zaroori|sab se aham|in short)\b", re.I)


def words(text):
    return concepts.words(text)


def detect_type(evidence):
    for kind, pattern in (
        ("interview", r"\b(?:job interview|interview questions|welcome to the interview)\b"),
        ("podcast", r"\b(?:welcome to (?:the|our) podcast|podcast episode)\b"),
        ("training", r"\b(?:welcome to (?:the|this) training|training session)\b"),
        ("seminar", r"\b(?:welcome to (?:the|this) seminar|today.s seminar)\b"),
        ("presentation", r"\b(?:welcome to (?:the|this|my) presentation|next slide)\b"),
    ):
        if any(re.search(pattern, item["text"], re.I) for item in evidence[:10]):
            return kind
    lecture = sum(bool(LECTURE.search(item["text"])) for item in evidence)
    meeting = sum(bool(MEETING.search(item["text"])) for item in evidence)
    if lecture >= 3 and lecture >= meeting:
        return "lecture"
    if meeting >= 1 and meeting >= lecture:
        return "meeting"
    return "conversation"


def windows(evidence, limit=330, overlap=48):
    """Count Unicode lexical tokens; split edited segments that exceed a complete window."""
    units = []
    for item in evidence:
        tokens = list(TOKEN.finditer(item["text"]))
        if len(tokens) <= limit:
            units.append((item, max(1, len(tokens))))
            continue
        original = list(TOKEN.finditer(item["original"]))
        for offset in range(0, len(tokens), limit - overlap):
            selected = tokens[offset:offset + limit]
            if not selected or (offset and len(selected) <= overlap):
                break
            start = round(offset * len(original) / len(tokens))
            end = round((offset + len(selected)) * len(original) / len(tokens))
            original_text = (item["original"][original[start].start():original[end - 1].end()]
                             if start < end else item["original"])
            units.append(({**item, "text": item["text"][selected[0].start():selected[-1].end()],
                           "original": original_text}, len(selected)))

    cursor = 0
    while cursor < len(units):
        end, size = cursor, 0
        while end < len(units) and size + units[end][1] <= limit:
            size += units[end][1]
            end += 1
        yield [item for item, _ in units[cursor:end]]
        if end == len(units):
            break
        next_cursor = end
        size = 0
        while next_cursor > cursor + 1 and size + units[next_cursor - 1][1] <= overlap:
            next_cursor -= 1
            size += units[next_cursor][1]
        cursor = next_cursor


def unique(items):
    seen = set()
    output = []
    for item in items:
        key = " ".join(TOKEN.findall(item["text"].casefold()))
        if key and key not in seen:
            seen.add(key)
            output.append(item)
    return output


def notes(evidence):
    groups = {key: [] for key in ("definitions", "explanations", "examples", "takeaways")}
    for index, item in enumerate(evidence):
        text = item["text"]
        if text.endswith("?"):
            if DEFINITION_QUESTION.search(text):
                following = evidence[index + 1:index + 3]
                terms = set(words(text))
                for next_item in following:
                    if next_item["start"] - item["end"] <= 15 and not next_item["text"].endswith("?") and (
                        terms.intersection(words(next_item["text"])) or DEFINITION.search(next_item["text"])
                    ):
                        groups["definitions"].append(next_item)
                        break
            continue
        for category, pattern in [
            ("definitions", DEFINITION), ("explanations", EXPLANATION),
            ("examples", EXAMPLE), ("takeaways", TAKEAWAY),
        ]:
            if pattern.search(text) and len(words(text)) >= 2:
                groups[category].append(item)
        if SCENARIO.search(text) and len(words(text)) >= 5:
            groups["examples"].append(item)
    return {key: unique(items) for key, items in groups.items()}


def natural_list(values):
    return ", ".join(values[:-1]) + " and " + values[-1] if len(values) > 1 else (values[0] if values else "")


def overview(content_type, topics, groups, decisions, actions, upcoming, progression):
    labels = {"lecture": "The lecture", "meeting": "The meeting", "conversation": "The conversation"}
    subject = labels.get(content_type, f"The {content_type}")
    opening = (f"{subject} covers {natural_list(topics)}." if topics else
               f"{subject} is organized chronologically in the report.")
    if len(progression) == 3:
        opening += (f" The opening sections cover {progression[0]['term']}, the middle sections cover "
                    f"{progression[1]['term']}, and the final sections cover {progression[2]['term']}.")
    counts = []
    if content_type == "meeting":
        counts = [(len(decisions), "decision"), (len(actions), "action item"), (len(upcoming), "next-meeting reference")]
    elif content_type == "lecture":
        counts = [(len(groups[key]), name) for key, name in [
            ("definitions", "definition"), ("explanations", "explanation"), ("examples", "example"),
        ]]
    found = [f"{number} {name}{'s' if number != 1 else ''}" for number, name in counts if number]
    return opening if not found else f"{opening} The report identifies {natural_list(found)} with source timestamps."


def compile_report(evidence, decisions, questions, upcoming, mode, checkpoint=lambda: None, actions=(),
                   content_type=None, keywords=()):
    sections, representatives = [], []
    content_type = content_type or detect_type(evidence)
    categories = notes(evidence)
    covered = set()
    salient = {(item["ordinal"], item["text"]) for item in [
        *decisions, *upcoming, *actions, *(item for items in categories.values() for item in items),
    ]}
    for window in windows(evidence):
        checkpoint()
        covered.update(item["ordinal"] for item in window)
        terms = Counter(word for item in window for word in set(words(item["text"])))
        topic = [item["term"] for item in concepts.rank(window, limit=3)]
        ranked = sorted(window, key=lambda item: (
            (item["ordinal"], item["text"]) in salient,
            not item["text"].endswith("?"),
            not item.get("uncertain", False),
            sum(terms[word] for word in set(words(item["text"]))) / max(3, len(words(item["text"]))) ** 0.5,
        ), reverse=True)
        important = [item for item in window if (item["ordinal"], item["text"]) in salient
                     or PROBLEMS.search(item["text"]) or SOLUTIONS.search(item["text"])]
        selected = unique([*important, *ranked[:max(2, (len(window) + 2) // 3)]])
        representatives.extend(item for item in ranked[:2] if len(words(item["text"])) >= 2 and
                               not item["text"].endswith("?"))
        sections.append({
            "start": window[0]["start"], "end": window[-1]["end"], "topics": topic,
            "items": sorted(selected, key=lambda item: (item["start"], window.index(item))),
        })
    if len(representatives) > 5:
        representatives = [representatives[round(i * (len(representatives) - 1) / 4)] for i in range(5)]
    action_sample = [actions[0], actions[-1]] if actions else []
    quick = unique(sorted(representatives + decisions[:2] + upcoming[:1] + action_sample,
                          key=lambda item: item["start"]))
    topics = [item["term"] for item in keywords[:5]] if keywords else [
        item["term"] for item in concepts.rank(evidence, limit=5)]
    progression = []
    if len(evidence) >= 12:
        for part in range(3):
            options = concepts.rank(evidence[part * len(evidence) // 3:(part + 1) * len(evidence) // 3], limit=6)
            representative = next((item for item in options if item["term"] not in {
                previous["term"] for previous in progression
            }), None)
            if representative:
                progression.append(representative)
    if content_type == "lecture" and not categories["takeaways"]:
        categories["takeaways"] = unique([*categories["definitions"][:3], *categories["explanations"][:3], *quick])[:8]
    interview_exchanges = []
    if content_type == "interview":
        for index, item in enumerate(evidence[:-1]):
            following = evidence[index + 1]
            if item["text"].endswith(("?", "؟")) and not following["text"].endswith(("?", "؟")):
                interview_exchanges.extend((item, following))
    return {
        "quick": quick, "sections": sections, "discussion": unique(evidence),
        "content_type": content_type, "topics": topics, "title": topics[0].capitalize() if topics else None,
        "overview": overview(content_type, topics, categories, decisions, actions, upcoming, progression),
        "progression": progression, **categories,
        "agenda": unique(item for item in evidence if AGENDA.search(item["text"])),
        "problems": unique(item for item in evidence if PROBLEMS.search(item["text"])),
        "solutions": unique(item for item in evidence if SOLUTIONS.search(item["text"])),
        "conclusions": unique(item for item in evidence if CONCLUSIONS.search(item["text"])),
        "questions": unique(questions), "next_meeting": unique(upcoming),
        "interview_exchanges": unique(interview_exchanges),
        "coverage": {"chunks": len(sections), "covered_segments": len(covered),
                     "total_segments": len({item["ordinal"] for item in evidence})},
        "profile": mode,
    }


def revision(report):
    topics = report["topics"]
    material = unique([*report["definitions"], *report["explanations"], *report["examples"], *report["takeaways"]])
    if not material:
        material = report["quick"]
    cards = []
    for item in material[:12]:
        matched = next((topic for topic in topics if re.search(rf"(?<!\w){re.escape(topic)}(?!\w)", item["text"], re.I)), None)
        if matched and len(topics) >= 3:
            pattern = rf"(?<!\w){re.escape(matched)}(?!\w)"
            prompt = re.sub(pattern, "____", item["text"], count=1, flags=re.I)
            distractors = [topic for topic in topics if topic != matched][:3]
            choices = sorted([matched, *distractors], key=str.casefold)
        else:
            prompt = f"Explain {matched} in your own words." if matched else "Explain the cited passage in your own words."
            choices = []
        cards.append({"prompt": prompt, "choices": choices, "answer": matched if choices else None, "evidence": item})
    return {"cards": cards}
