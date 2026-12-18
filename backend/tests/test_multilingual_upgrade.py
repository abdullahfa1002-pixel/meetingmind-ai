import sqlite3
import re
from datetime import date
from pathlib import Path
from threading import Event

from fastapi.testclient import TestClient

from backend.app import analysis, language, media, minutes, reports, retrieval
from backend.app.db import Meeting, initialize
from backend.app.main import create_app
from backend.app.roman import URDU, romanize
from backend.tests.test_meetingmind import API, wait_status


def test_contextual_romanization_preserves_latin_script():
    assert romanize("علی تم فرنٹ اینڈ جمعہ تک مکمل کر لینا۔") == "Ali tum frontend Jumma tak complete kar lena."
    assert romanize("Ahmed will handle the backend. باقی کام ہم پیر کو کریں گے۔") == (
        "Ahmed will handle the backend. Baqi kaam hum Peer ko karenge.")
    assert romanize("آج ہم project کی deadline discuss کریں گے اور پھر database کا کام شروع کریں گے۔") == (
        "Aaj hum project ki deadline discuss karenge aur phir database ka kaam shuru karenge.")
    assert not URDU.search(romanize("ڈاٹا کی delivery ۲۴-۱۲-۲۰۲۶ کو ہوگی۔"))


def test_mixed_actions_have_evidence_and_distinct_dates():
    texts = ["Ali ye kaam Friday tak kar lena.", "Ahmed will prepare the database.",
             "Kal tak assignment complete karni hai.", "Is task ki responsibility Hamza ki hogi.",
             "Monday se frontend development start karenge.", "Next meeting Tuesday ko hogi.",
             "We should change the server.", "We decided to keep SQLite."]
    segments = [{"id": i, "start": i * 5, "end": i * 5 + 5, "text": value} for i, value in enumerate(texts)]
    tasks, decisions, _, questions, upcoming, _ = analysis.extract(segments, ["Ali", "Ahmed", "Hamza"], date(2026, 12, 17))
    assert len(tasks) == 5
    assert [task["assignee"] for task in tasks] == ["Ali", "Ahmed", None, "Hamza", None]
    assert tasks[0]["deadline"] == tasks[2]["deadline"] == date(2026, 12, 18)
    assert tasks[4]["start_date"] == date(2026, 12, 21) and tasks[4]["deadline"] is None
    assert tasks[4]["evidence"]["start"] == 20
    assert decisions[0]["text"] == texts[-1] and len(decisions) == 1
    assert upcoming[0]["text"] == texts[5] and not questions


def test_minutes_coverage_contains_late_actions_and_long_edited_segments():
    raw = [{"id": i, "start": i, "end": i + 1, "text": f"Discussed topic {i} and its implications."} for i in range(180)]
    raw[90]["text"] = "The database migration is blocked by access permissions."
    raw[-1]["text"] = "Ali will publish the final report by Friday."
    raw.append({"id": 180, "start": 180, "end": 200, "text": " ".join(f"detail{i}" for i in range(700))})
    evidence = list(analysis.sentences(raw))
    counts = []
    report = minutes.compile_report(evidence, [], [], [], "fast", lambda: counts.append(1))
    assert report["coverage"]["chunks"] == len(counts) > 4
    assert report["coverage"]["covered_segments"] == report["coverage"]["total_segments"] == 181
    assert any("database migration" in item["text"] for item in report["problems"])
    assert any("final report" in item["text"] for item in report["discussion"])
    assert any("detail699" in item["text"] for item in report["discussion"])


def test_backward_compatible_migration(tmp_path):
    with sqlite3.connect(tmp_path / "meetingmind.sqlite3") as connection:
        connection.executescript("""
            CREATE TABLE meetings (id TEXT PRIMARY KEY, title TEXT, date DATE, participants JSON, language TEXT,
            requested_language TEXT, duration FLOAT, demo BOOLEAN, media TEXT, created_at TEXT);
            INSERT INTO meetings VALUES ('legacy','Preserve me','2026-12-17','[]','en','auto',12,0,NULL,'2026-12-17');
        """)
    sessions = initialize(tmp_path)
    with sessions() as session:
        meeting = session.get(Meeting, "legacy")
        assert meeting.title == "Preserve me" and meeting.output_language == "mixed" and meeting.processing_mode == "balanced"
    sessions.kw["bind"].dispose()
    initialize(tmp_path).kw["bind"].dispose()


def post_recording(client, content=b"same audio"):
    result = client.post(f"{API}/meetings", files={"file": ("example.wav", content)}, data={
        "title": "Upgrade fixture", "meeting_date": "2026-12-17", "participants": "Ali", "language": "auto",
    })
    assert result.status_code == 202, result.text
    return f"{API}/meetings/{result.json()['id']}"


def test_early_original_retry_cache_and_language_views(tmp_path, monkeypatch):
    inference_calls = []
    monkeypatch.setattr(media, "prepare", lambda source, clip: clip.write_bytes(b"wav") and 10)

    def infer(*args):
        inference_calls.append(args[1])
        return [{"start": 0.1, "end": 9.5, "text": "علی تم فرنٹ اینڈ جمعہ تک مکمل کر لینا۔"}], "ur"

    monkeypatch.setattr(media, "transcribe", infer)
    original_extract = analysis.extract
    analysis_entered = Event()
    release = Event()

    def fail_first(*args, **kwargs):
        if not analysis_entered.is_set():
            analysis_entered.set()
            release.wait(5)
            raise RuntimeError("test failure after transcript")
        return original_extract(*args, **kwargs)

    monkeypatch.setattr(analysis, "extract", fail_first)
    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        path = post_recording(client)
        try:
            assert analysis_entered.wait(5)
            first = client.get(path + "/transcript?output_language=original").json()[0]
            assert first["text"].startswith("علی")
            assert client.get(path + "/status").json()["status"] == "running"
        finally:
            release.set()
        wait_status(client, path, "failed")
        assert client.post(path + "/retry").status_code == 202
        wait_status(client, path, "ready")
        assert client.get(path + "/transcript").json()[0]["text"] == "Ali tum frontend Jumma tak complete kar lena."
        assert client.get(path + "/export/pdf?include_transcript=true").content.startswith(b"%PDF")
        response = client.post(path + "/chat", json={"question": "Ali ko kya task diya gaya?"}).json()
        assert response["evidence"][0]["start"] == 0.1 and response["answer"].startswith("Meeting mein")
        duplicate = post_recording(client)
        wait_status(client, duplicate, "ready")
        assert inference_calls == ["auto"]
        assert client.get(duplicate + "/status").json()["timings"]["transcription_cache_hit"] is True
        assert not (Path(tmp_path) / path.rsplit("/", 1)[1] / "transcript.faiss").exists()


def test_cancel_queued_upload(tmp_path):
    with TestClient(create_app(tmp_path, run_worker=False)) as client:
        path = post_recording(client)
        assert client.post(path + "/cancel").json()["status"] == "cancelled"
        assert client.post(path + "/retry").json()["status"] == "queued"


def test_assistant_routes_roman_queries_and_rejects_missing_tasks():
    source = {"text": "Monday se database ka kaam shuru karenge.", "start": 12}
    from types import SimpleNamespace

    task = SimpleNamespace(title=source["text"], assignee=None, start_text="Monday", start_date=None, evidence=source)
    assert retrieval.structured_evidence("Database ka kaam kab start hoga?", {}, [task], []) == [source]
    assert retrieval.structured_evidence("Ali ko kya task diya gaya?", {}, [task], []) == []


def test_english_translation_flags_changed_source_details():
    original = "علی تم فرنٹ اینڈ جمعہ تک مکمل کر لینا۔"
    assert language.checked_translation(original, "Ali, finish the frontend by Friday.") == (
        "Ali, finish the frontend by Friday.")
    assert language.checked_translation(original, "Deliver it tomorrow.").startswith("[Translation needs review]")


def test_original_script_report_spans_pages():
    from types import SimpleNamespace

    meeting = SimpleNamespace(title="اجلاس", date=date(2026, 12, 17), duration=120.0, language="ur", demo=False)
    passages = [
        {"start": i, "text": f"علی نے رپورٹ اور میٹنگ کی تفصیل بتائی۔ {i}"}
        for i in range(90)
    ]
    summary = {"text": "اجلاس کی تفصیل", "topics": ["meeting"], "questions": [], "next_meeting": []}
    pdf = reports.pdf(meeting, summary, [], [], passages)
    assert pdf.startswith(b"%PDF")
    assert any(int(count) > 1 for count in re.findall(rb"/Count (\d+)", pdf))
