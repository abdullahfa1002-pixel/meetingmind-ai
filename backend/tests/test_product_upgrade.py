from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.app import media, minutes
from backend.app.main import create_app
from backend.app.schemas import MeetingInput


def test_readiness_and_workspace_search(tmp_path):
    with TestClient(create_app(tmp_path, run_worker=False)) as client:
        assert client.get("/api/v1/ready").json() == {"status": "ok"}
        services = client.get("/api/v1/services").json()
        assert services["database"] == "connected"
        assert services["worker"] == "disabled"
        assert client.get("/api/v1/dashboard").json()["recordings"] == 0
        assert {"id": "ar", "label": "Arabic"} in client.get("/api/v1/settings").json()["source_languages"]
        demo = client.post("/api/v1/demo").json()["id"]
        matches = client.get("/api/v1/dashboard/search", params={"q": "SQLite"}).json()
        assert {(item["label"], item["meeting_id"]) for item in matches} >= {("Decision", demo), ("Transcript", demo)}
        assert client.get("/api/v1/dashboard/search", params={"q": "%_"}).json() == []
        assert client.get("/api/v1/meetings?recorded=true").json()["items"] == []


def test_arabic_source_is_not_relabeled_urdu_and_timestamps_are_bounded():
    row = SimpleNamespace(start=-.1, end=4.11, text="مرحبا بالعالم", avg_logprob=-.1, no_speech_prob=.02)
    model = SimpleNamespace(transcribe=lambda *args, **kwargs: (iter([row]), None))
    segments, detected = media.transcribe_with_model("audio.wav", "ar", model)
    assert detected == segments[0]["source_language"] == "ar"
    bounded = media.bounded_segments(segments, 3.636)
    assert bounded[0]["start"] == 0
    assert bounded[0]["end"] == 3.636
    assert bounded[0]["text"] == row.text
    assert MeetingInput(title="Arabic fixture", date="2026-12-29", language="ar").language == "ar"


def test_interview_report_preserves_source_turns_without_inventing_answers():
    evidence = [
        {"ordinal": i, "segment_id": i + 1, "start": i * 4, "end": i * 4 + 4,
         "text": text, "original": text, "uncertain": False}
        for i, text in enumerate([
            "Welcome to the interview.", "How does the cache work?", "It stores previous results.", "What comes next?"
        ])
    ]
    report = minutes.compile_report(evidence, [], [], [], "balanced")
    assert report["content_type"] == "interview"
    assert [row["segment_id"] for row in report["interview_exchanges"]] == [2, 3]
