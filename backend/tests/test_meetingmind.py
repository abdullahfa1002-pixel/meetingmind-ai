import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app import analysis, media, retrieval
from backend.app.main import create_app

API = "/api/v1"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, run_worker=False, max_upload=32)) as client:
        yield client


def upload(client, filename="test.wav", content=b"wave"):
    return client.post(f"{API}/meetings", files={"file": (filename, content)},
                       data={"title": "Planning meeting", "meeting_date": "2026-12-17", "participants": "Ali"})


def test_upload_and_meeting_crud(client):
    assert client.post(f"{API}/demo", headers={"Origin": "https://example.com"}).status_code == 403
    assert client.get(f"{API}/health", headers={"Host": "example.com"}).status_code == 400
    assert upload(client, "notes.txt").status_code == 415
    assert upload(client, content=b"").status_code == 422
    assert upload(client, content=b"x" * 33).status_code == 413
    response = upload(client, "../../recording.wav")
    assert response.status_code == 202, response.text
    identifier = response.json()["id"]
    path = f"{API}/meetings/{identifier}"
    assert client.get(path).json()["media"] == "recording.wav"
    assert client.get(path + "/status").json()["status"] == "queued"
    assert client.patch(path, json={"title": "  Renamed  "}).json()["title"] == "Renamed"
    assert client.patch(path, json={"title": " "}).status_code == 422
    assert client.get(f"{API}/meetings?q=Renamed").json()["items"][0]["id"] == identifier
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404


def test_demo_task_chat_exports_and_persistence(tmp_path):
    app = create_app(tmp_path, run_worker=False)
    with TestClient(app) as client:
        identifier = client.post(f"{API}/demo").json()["id"]
        path = f"{API}/meetings/{identifier}"
        assert client.post(f"{API}/demo").json()["id"] == identifier
        assert client.get(path).json()["demo"] is True
        task = client.post(path + "/tasks", json={"title": "Send agenda"}).json()
        assert client.patch(f"{API}/tasks/{task['id']}", json={"status": "Completed"}).status_code == 200
        assert client.get(f"{API}/dashboard").json()["counts"]["Completed"] == 1
        result = client.post(path + "/chat", json={"question": "What was Ali assigned?"}).json()
        assert "Ali" in result["evidence"][0]["text"]
        unsupported = client.post(path + "/chat", json={"question": "Who owns the helicopter?"}).json()
        assert unsupported["evidence"] == []
        assert client.get(path + "/export/pdf").content.startswith(b"%PDF-")
        assert "00:00:00,000 --> 00:00:08,000" in client.get(path + "/export/srt").text
        assert "Send agenda" in client.get(path + "/export/csv").text
        assert client.post(path + "/retry").status_code == 409
    with TestClient(create_app(tmp_path, run_worker=False)) as client:
        assert client.get(path).json()["title"] == "Capstone project kickoff"
        assert len(client.get(path + "/chat").json()) == 2
        assert client.delete(f"{API}/demo").status_code == 204
        assert client.get(path + "/chat").status_code == 404
        assert client.get(f"{API}/tasks").json() == []


def test_extraction_keeps_deadlines_and_sources():
    segments = [
        {"id": 1, "start": 5, "end": 8, "text": "Ali will publish the dashboard by Friday."},
        {"id": 2, "start": 9, "end": 11, "text": "We decided to use SQLite. How will we measure WER?"},
        {"id": 3, "start": 12, "end": 14, "text": "We need to prepare a test plan."},
        {"id": 4, "start": 15, "end": 16, "text": "Our next meeting is next Monday."},
    ]
    tasks, decisions, keywords, questions, upcoming, _ = analysis.extract(segments, ["Ali"], date(2026, 12, 17))
    assert tasks[0]["assignee"] == "Ali"
    assert tasks[0]["deadline_text"] == "Friday"
    assert tasks[0]["deadline"] == date(2026, 12, 18)
    assert tasks[0]["evidence"]["start"] == 5
    assert tasks[1]["assignee"] is None and tasks[1]["deadline"] is None
    assert len(decisions) == len(questions) == len(upcoming) == 1
    assert keywords
    assert analysis.normalize_deadline("next Monday", date(2026, 12, 21)) == date(2026, 12, 28)


def test_persistent_faiss_with_mock_embeddings(tmp_path, monkeypatch):
    pytest.importorskip("faiss")
    import numpy as np

    def encode(texts, **_):
        return np.array([[1, 0] if "dashboard" in value.lower() else [0, 1] for value in texts], dtype="float32")

    monkeypatch.setattr(retrieval, "encoder", lambda: SimpleNamespace(encode=encode))
    retrieval.build(tmp_path, [
        {"id": 1, "start": 0, "end": 2, "text": "Ali will work on the dashboard."},
        {"id": 2, "start": 2, "end": 4, "text": "The group discussed SQLite."},
    ])
    assert (tmp_path / "transcript.faiss").is_file()
    assert retrieval.retrieve(tmp_path, "Who owns the dashboard?")[0]["segment_id"] == 1


def wait_status(client, path, expected):
    for _ in range(100):
        job = client.get(path + "/status").json()
        if job["status"] in {"ready", "failed"}:
            assert job["status"] == expected, job
            return
        time.sleep(0.05)
    pytest.fail("The worker did not reach a terminal state.")


def test_background_job_edit_and_regenerate(tmp_path, monkeypatch):
    monkeypatch.setattr(media, "prepare", lambda *_: 15.0)
    monkeypatch.setattr(media, "transcribe", lambda *_: ([
        {"start": 0.0, "end": 12.0, "text": "Ali will publish the dashboard by Friday."}
    ], "en"))
    monkeypatch.setattr(retrieval, "build", lambda *_: None)
    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        identifier = upload(client).json()["id"]
        path = f"{API}/meetings/{identifier}"
        wait_status(client, path, "ready")
        segment = client.get(path + "/transcript").json()[0]
        assert client.get(path).json()["tasks"][0]["assignee"] == "Ali"
        assert client.patch(f"{path}/transcript/{segment['id']}", json={"text": "Ali will send notes."}).status_code == 200
        assert client.post(path + "/chat", json={"question": "What happened?"}).status_code == 409
        assert client.post(path + "/regenerate").status_code == 202
        wait_status(client, path, "ready")
        updated = client.get(path).json()["summary"]
        assert "send notes" in updated["text"]
        assert updated["structured"]["quick"][0]["text"] == "Ali will send notes."
        assert client.delete(path).status_code == 204
        assert not (Path(tmp_path) / identifier).exists()


def test_worker_failure_and_retry(tmp_path, monkeypatch):
    def invalid(*_):
        raise media.MediaError("Could not decode an audio track from the recording.")

    monkeypatch.setattr(media, "prepare", invalid)
    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        path = f"{API}/meetings/{upload(client).json()['id']}"
        wait_status(client, path, "failed")
        assert "decode" in client.get(path + "/status").json()["error"]
        assert client.post(path + "/retry").status_code == 202
        wait_status(client, path, "failed")
