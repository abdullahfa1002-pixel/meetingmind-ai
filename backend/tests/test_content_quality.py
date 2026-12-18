from datetime import date

from fastapi.testclient import TestClient

from backend.app import analysis, concepts, media, minutes, retrieval
from backend.app.main import create_app
from backend.tests.test_meetingmind import API, wait_status


LECTURE = [
    "Aik ek mein par aap aur bhi hai hain. Today in this lecture we discuss database indexes.",
    "A covering index is defined as an index that contains every column used by a query.",
    "For example, a covering index can avoid a table lookup.",
    "A query planner uses statistics because it must estimate the cost of accessing rows.",
    "Ali will prepare the database by Friday.",
    "Remember: A clustered index controls the physical ordering of rows.",
    "In conclusion, a query planner compares access paths.",
]


def test_lecture_extracts_cited_notes_and_filters_multilingual_stopwords():
    evidence = list(analysis.sentences([
        {"id": i, "start": i * 9, "end": i * 9 + 8, "text": line} for i, line in enumerate(LECTURE)
    ]))
    assert minutes.detect_type(evidence) == "lecture"
    tasks, decisions, terms, questions, upcoming, _ = analysis.extract(
        [], ["Ali"], date(2026, 12, 17), evidence=evidence, meeting=False)
    assert not tasks and not decisions
    assert "covering index" in {item["term"] for item in terms}
    assert not set().union(*(item["term"].split() for item in terms)) & concepts.STOP
    report = minutes.compile_report(evidence, decisions, questions, upcoming, "balanced", keywords=terms)
    assert report["definitions"][0]["start"] == 9
    assert report["examples"][0]["start"] == 18
    assert report["conclusions"][0]["start"] == 54
    assert report["coverage"]["covered_segments"] == 7
    assert "covering index" in report["overview"] and LECTURE[2] not in report["overview"]


def test_content_override_reuses_saved_transcript_and_revision_is_on_demand(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(media, "prepare", lambda *_: 63)

    def recognize(*args):
        calls.append(True)
        return [{"start": i * 9, "end": i * 9 + 8, "text": line} for i, line in enumerate(LECTURE)], "en"

    monkeypatch.setattr(media, "transcribe", recognize)
    monkeypatch.setattr(retrieval, "build", lambda *_: None)
    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        created = client.post(f"{API}/meetings", files={"file": ("lecture.wav", b"audio")},
                              data={"title": "Sample", "meeting_date": "2026-12-17", "content_type": "meeting"})
        path = f"{API}/meetings/{created.json()['id']}"
        wait_status(client, path, "ready")
        assert client.get(path).json()["tasks"]
        assert client.get(path + "/revision").status_code == 409
        assert client.patch(path, json={"content_type": "lecture"}).status_code == 200
        wait_status(client, path, "ready")
        result = client.get(path).json()
        assert len(calls) == 1
        assert result["summary"]["structured"]["content_type"] == "lecture"
        assert not result["tasks"] and not result["decisions"]
        cards = client.get(path + "/revision").json()["cards"]
        assert cards and all(card["evidence"]["segment_id"] for card in cards)
        assert cards[0]["answer"] in cards[0]["choices"]
        assert client.get(path + "/export/minutes").text.find("Definitions") >= 0
