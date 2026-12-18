import argparse
import json
import time
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.app.main import create_app


def verify(recording: Path, working: Path, model: str, question: str, reference: str | None):
    started = time.monotonic()
    with TemporaryDirectory(dir=working) as directory, TestClient(
        create_app(directory), base_url="http://localhost"
    ) as client:
        prefix = "/api/v1"
        response = client.put(f"{prefix}/settings", json={"whisper_model": model})
        response.raise_for_status()
        with recording.open("rb") as handle:
            response = client.post(f"{prefix}/meetings", files={"file": (recording.name, handle)},
                                   data={"title": "Recording smoke check", "meeting_date": str(date.today()),
                                         "language": "en", "participants": "Ali,Sara"})
        response.raise_for_status()
        meeting_path = f"{prefix}/meetings/{response.json()['id']}"
        last = None
        while time.monotonic() - started < 900:
            job = client.get(meeting_path + "/status").json()
            if job != last:
                print(job, flush=True)
                last = job
            if job["status"] == "failed":
                raise RuntimeError(job["error"])
            if job["status"] == "ready":
                break
            time.sleep(1)
        else:
            raise TimeoutError("Meeting processing exceeded 15 minutes.")
        meeting = client.get(meeting_path).json()
        transcript = client.get(meeting_path + "/transcript").json()
        assert transcript and meeting["summary"]["text"]
        response = client.post(meeting_path + "/chat", json={"question": question})
        response.raise_for_status()
        assert response.json()["evidence"], response.json()
        pdf = client.get(meeting_path + "/export/pdf")
        assert pdf.content.startswith(b"%PDF-")
        print(json.dumps({"seconds": round(time.monotonic() - started, 2), "meeting": meeting,
                          "transcript": transcript, "answer": response.json()}, ensure_ascii=True))
        if reference:
            from scripts.evaluate import words, edit_distance

            expected = words(reference)
            observed = words(" ".join(item["text"] for item in transcript))
            if expected:
                print(f"Fixture WER: {edit_distance(expected, observed) / len(expected):.3f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("recording", type=Path)
    parser.add_argument("--work-dir", type=Path, default=Path("storage"))
    parser.add_argument("--whisper", default="tiny")
    parser.add_argument("--question", default="Who will finish the dashboard?")
    parser.add_argument("--reference")
    args = parser.parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=True)
    verify(args.recording, args.work_dir, args.whisper, args.question, args.reference)
