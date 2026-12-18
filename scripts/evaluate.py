import argparse
import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from backend.app.analysis import extract, sentences
from backend.app.minutes import compile_report
from backend.app.retrieval import build, retrieve


def words(text):
    return re.findall(r"\w+", text.casefold())


def edit_distance(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for i, expected in enumerate(reference, 1):
        current = [i]
        for j, actual in enumerate(hypothesis, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (expected != actual)))
        previous = current
    return previous[-1]


def lcs_length(reference, hypothesis):
    previous = [0] * (len(hypothesis) + 1)
    for expected in reference:
        current = [0]
        for j, actual in enumerate(hypothesis, 1):
            current.append(previous[j - 1] + 1 if expected == actual else max(previous[j], current[-1]))
        previous = current
    return previous[-1]


def evaluate(fixtures, work_directory, models):
    hits = predicted = expected = owner_hits = deadline_hits = 0
    reciprocal_ranks, recall, rouge = [], [], []
    started = monotonic()
    for case in fixtures:
        segments = [{"id": i, **item} for i, item in enumerate(case["segments"])]
        annotations = {item["segment"]: item for item in case["actions"]}
        names = sorted({item["assignee"] for item in annotations.values() if item["assignee"]})
        evidence = list(sentences(segments, names))
        tasks, decisions, _, questions, next_meeting, _ = extract(
            segments, names, date.fromisoformat(case["meeting_date"]), evidence=evidence)
        report = compile_report(evidence, decisions, questions, next_meeting, "balanced",
                                actions=[task["evidence"] for task in tasks])
        summary = " ".join(item["text"] for item in report["quick"])
        predicted += len(tasks)
        expected += len(annotations)
        matched = set()
        for task in tasks:
            source = task["evidence"]["segment_id"]
            if source in matched or source not in annotations:
                continue
            matched.add(source)
            hits += 1
            owner_hits += task["assignee"] == annotations[source]["assignee"]
            deadline = task["deadline"].isoformat() if task["deadline"] else None
            deadline_hits += deadline == annotations[source]["deadline"]
        gold_words, model_words = words(case["summary"]), words(summary)
        rouge.append(2 * lcs_length(gold_words, model_words) / (len(gold_words) + len(model_words)))
        if models:
            with TemporaryDirectory(dir=work_directory) as directory:
                build(Path(directory), segments)
                for question in case["retrieval"]:
                    relevant = set(question["relevant_segments"])
                    sources = retrieve(Path(directory), question["question"])
                    retrieved = [source["segment_id"] for source in sources]
                    recall.append(len(relevant.intersection(retrieved)) / len(relevant))
                    reciprocal_ranks.append(next((1 / i for i, value in enumerate(retrieved, 1)
                                                 if value in relevant), 0))
    report = dict(
        cases=len(fixtures), extracted_tasks=predicted, annotated_tasks=expected,
        action_precision=hits / predicted if predicted else 0,
        action_recall=hits / expected if expected else 0,
        action_f1=2 * hits / (predicted + expected) if predicted + expected else 0,
        owner_accuracy=owner_hits / hits if hits else 0,
        deadline_accuracy=deadline_hits / hits if hits else 0,
        rouge_l_f1=sum(rouge) / len(rouge) if rouge else 0,
        elapsed_seconds=round(monotonic() - started, 2),
    )
    if models and rouge and recall:
        report.update(recall_at_5=sum(recall) / len(recall),
                      mean_reciprocal_rank=sum(reciprocal_ranks) / len(reciprocal_ranks))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixtures", type=Path, default=Path("docs/evaluation_samples.json"))
    parser.add_argument("--work-dir", type=Path, default=Path("storage"))
    parser.add_argument("--models", action="store_true", help="Also run the multilingual semantic retrieval model.")
    args = parser.parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=True)
    print(json.dumps(evaluate(json.loads(args.fixtures.read_text(encoding="utf-8")), args.work_dir, args.models),
                     indent=2))
