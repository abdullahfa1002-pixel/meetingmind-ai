"""Compare ASR profiles or analyze an existing transcript without changing stored data."""
import argparse
import json
import sqlite3
from datetime import date
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from backend.app import analysis, media, minutes
from backend.app.resources import memory_snapshot
from scripts.evaluate import edit_distance, words


def report(segments, participants, reference, kind, timings, before=None):
    started = perf_counter()
    evidence = list(analysis.sentences(segments, participants))
    timings["romanization"] = round(perf_counter() - started, 3)
    kind = kind if kind != "auto" else minutes.detect_type(evidence)
    tasks, decisions, keywords, questions, upcoming, _ = analysis.extract(
        segments, participants, reference, evidence=evidence, metrics=timings, meeting=kind == "meeting")
    started = perf_counter()
    compiled = minutes.compile_report(evidence, decisions, questions, upcoming, "balanced",
                                      content_type=kind, keywords=keywords, actions=[task["evidence"] for task in tasks])
    timings["summarization"] = round(perf_counter() - started, 3)
    output = {
        "content_type": kind, "overview": compiled["overview"], "keywords": [item["term"] for item in keywords],
        "coverage": compiled["coverage"], "categories": {
            key: len(compiled[key]) for key in ("definitions", "explanations", "examples", "takeaways")},
        "tasks": len(tasks), "decisions": len(decisions), "timings_s": timings, **memory_snapshot(),
    }
    if before:
        output["before_keywords"], output["old_summary_words"] = before
    print(json.dumps(output, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--audio", type=Path, help="A prepared 16 kHz mono WAV file")
    source.add_argument("--meeting", help="ID to read without modifying the database")
    parser.add_argument("--database", type=Path, default=Path("storage/meetingmind.sqlite3"))
    parser.add_argument("--model", choices=["base", "small"], default="base")
    parser.add_argument("--language", choices=["auto", "en", "ur"], default="auto")
    parser.add_argument("--reference-file", type=Path)
    parser.add_argument("--content-type", choices=["auto", "meeting", "lecture", "conversation"], default="auto")
    parser.add_argument("--report", action="store_true", help="Include summary analysis for a new audio run")
    args = parser.parse_args()
    timing = {}
    if args.meeting:
        started = perf_counter()
        with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            details = db.execute("SELECT participants,date FROM meetings WHERE id=?", (args.meeting,)).fetchone()
            if not details:
                parser.error("Meeting ID does not exist.")
            segments = [dict(item) for item in db.execute(
                "SELECT id,ordinal,start,end,text,uncertain FROM transcript_segments WHERE meeting_id=? ORDER BY ordinal",
                (args.meeting,))]
            old = db.execute("SELECT text FROM meeting_summaries WHERE meeting_id=?", (args.meeting,)).fetchone()
            old_keywords = [item[0] for item in db.execute(
                "SELECT term FROM keywords WHERE meeting_id=? ORDER BY id LIMIT 6", (args.meeting,))]
        timing["database_read"] = round(perf_counter() - started, 3)
        report(segments, json.loads(details["participants"]), date.fromisoformat(details["date"]),
               args.content_type, timing, (old_keywords, len(words(old["text"])) if old else 0))
    else:
        started = perf_counter()
        settings = SimpleNamespace(device="cpu", whisper_model=args.model)
        segments, detected = media.transcribe(args.audio, args.language, settings, "balanced", timing)
        timing["transcription_total"] = round(perf_counter() - started, 3)
        timing["speech_recognition"] = round(timing["transcription_total"] - timing.get("model_loading", 0), 3)
        actual = words(" ".join(item["text"] for item in segments))
        result = {"threads": media.cpu_threads(), "model": args.model, "detected": detected,
                  "segments": len(segments), "content_words": len(actual), **timing, **memory_snapshot()}
        if args.reference_file:
            expected = words(args.reference_file.read_text(encoding="utf-8-sig"))
            result["reference_content_words"] = len(expected)
            result["content_word_error_rate"] = round(edit_distance(expected, actual) / len(expected), 4)
        print(json.dumps(result, ensure_ascii=True), flush=True)
        if args.report:
            report([{"id": index, **item} for index, item in enumerate(segments)], [], date.today(),
                   args.content_type, timing)
