"""Benchmark real upload-to-ready and report timings without reusing transcript rows."""
import argparse
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.app.main import create_app
from scripts.evaluate import edit_distance, words


def run(client, recording, profile, language, question, reference=None, index=False):
    started = time.perf_counter()
    with recording.open("rb") as handle:
        uploaded = client.post("/api/v1/meetings", files={"file": (recording.name, handle)}, data={
            "title": recording.stem, "meeting_date": "2026-12-17", "language": language,
            "processing_mode": profile, "participants": "Ali, Ahmed, Hamza",
        })
    uploaded.raise_for_status()
    route = f"/api/v1/meetings/{uploaded.json()['id']}"
    deadline = started + 900
    while time.perf_counter() < deadline:
        job = client.get(route + "/status").json()
        if job["status"] == "ready":
            break
        if job["status"] == "failed":
            raise RuntimeError(job)
        time.sleep(0.1)
    else:
        raise TimeoutError(recording.name)
    ready = time.perf_counter()
    detail = client.get(route).json()
    original = client.get(route + "/transcript?output_language=original").json()
    roman = client.get(route + "/transcript?output_language=roman").json()
    pdf_start = time.perf_counter()
    pdf = client.get(route + "/export/pdf?include_transcript=true")
    pdf.raise_for_status()
    pdf_time = time.perf_counter() - pdf_start
    result = {
        "fixture": recording.name, "mode": profile, "requested_language": language, "detected": detail["language"],
        "duration": round(detail["duration"], 2), "ready": round(ready - started, 3), "pdf": round(pdf_time, 3),
        "through_pdf": round(ready - started + pdf_time, 3), "stages": job["timings"],
        "coverage": detail["summary"]["structured"]["coverage"],
        "original": [item["text"] for item in original], "roman": [item["text"] for item in roman],
    }
    if question:
        ask_start = time.perf_counter()
        response = client.post(route + "/chat", json={"question": question, "output_language": "roman"})
        response.raise_for_status()
        result["assistant"] = {
            "seconds": round(time.perf_counter() - ask_start, 3),
            "source_count": len(response.json()["evidence"]), "mode": response.json()["mode"],
        }
    if index:
        response = client.post(route + "/prepare-search")
        response.raise_for_status()
        assert response.json()["status"] == "ready"
        after_index = client.get(route + "/status").json()["timings"]
        result["search_stages"] = {key: value for key, value in after_index.items() if key.startswith("embedding_")}
    if reference:
        expected = words(reference)
        actual = words(" ".join(result["original"]))
        if expected:
            result["reference_words"] = len(expected)
            result["word_errors"] = edit_distance(expected, actual)
            result["wer"] = round(result["word_errors"] / len(expected), 4)
    print(json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--work-dir", type=Path, default=Path("storage"))
    parser.add_argument("--mode", choices=["fast", "balanced", "high"], default="balanced")
    parser.add_argument("--language", choices=["auto", "en", "ur"], default="auto")
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--question")
    parser.add_argument("--index", action="store_true", help="Also benchmark on-demand semantic indexing")
    parser.add_argument("--reference-file", type=Path)
    args = parser.parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=True)
    for recording in args.files:
        for _ in range(args.repeat):
            with TemporaryDirectory(dir=args.work_dir) as directory:
                with TestClient(create_app(directory), base_url="http://localhost") as client:
                    run(client, recording, args.mode, args.language, args.question,
                        args.reference_file.read_text(encoding="utf-8-sig") if args.reference_file else None, args.index)
