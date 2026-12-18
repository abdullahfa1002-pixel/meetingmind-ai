import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import generative, media, providers
from backend.app.main import create_app
from backend.tests.test_meetingmind import wait_status


def evidence(text, identity=1, start=0):
    return {"segment_id": identity, "start": start, "end": start + 12, "text": text,
            "original": text, "uncertain": False}


def test_window_coverage_and_source_validation():
    items = [evidence(f"Route {number} has a gateway. " * 135, number, number * 15) for number in range(1, 9)]
    chunks = list(generative.windows(items))
    assert {part["segment_id"] for window in chunks for part in window} == set(range(1, 9))
    assert all(sum(generative.estimated_tokens(item["text"]) for item in window) <= 965 for window in chunks)
    sources = {1: evidence("An index stores searchable keys. The test returned 12 rows.")}
    note = {"title": "Index", "paragraph": "The index stores keys and the example returned 12 rows.",
            "source_ids": [1], "kind": "definition"}
    assert generative.notes_from([note], sources)[0]["sources"] == list(sources.values())
    assert generative.notes_from([{**note, "source_ids": [700]}, {**note, "paragraph": note["paragraph"].replace("12", "42")}],
                                 sources) == []
    assert not generative.grounded("The index stores searchable keys. The security team monitors malware.",
                                   list(sources.values()))
    assert not generative.grounded("PAN (Personal Area Network) uses a gateway.", [
        evidence("The PAN uses a gateway."),
    ])
    assert generative.corrections_from(
        [{"source_id": 1, "original_phrase": "searchable keys", "replacement": "search keys", "reason": "Term consistency."}],
        sources,
    )[0]["corrected"].startswith("An index stores search keys")
    assert sources[1]["original"].startswith("An index stores searchable keys")


def test_cloud_consent_and_retry_without_exposing_secrets(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only-secret")
    with pytest.raises(providers.ProviderError, match="Confirm"):
        providers.configure("groq", "model")
    service = providers.configure("groq", "model", consent=True)
    assert "test-only-secret" not in repr(service)
    assert "test-only-secret" not in str(providers.catalog())
    calls = []
    real_client = httpx.Client

    def request(req):
        calls.append(req)
        assert req.url.host == "api.groq.com"
        assert req.headers["authorization"] == "Bearer test-only-secret"
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"notes":[]}'}}]})

    monkeypatch.setattr(providers.httpx, "Client", lambda **kwargs: real_client(
        **kwargs, transport=httpx.MockTransport(request)))
    assert service.generate("system", "fictional fixture") == {"notes": []}
    assert len(calls) == 2
    with pytest.raises(providers.ProviderError, match="loopback"):
        providers.local_url("http://127.0.0.1.example.com:8080")


@pytest.mark.parametrize("name,host", [
    ("openai", "api.openai.com"), ("gemini", "generativelanguage.googleapis.com"), ("ollama", "127.0.0.1"),
])
def test_provider_response_shapes(name, host, monkeypatch):
    monkeypatch.setenv(f"{name.upper()}_API_KEY", "fixture")
    service = providers.configure(name, "fake-model", consent=True)
    real_client = httpx.Client

    def request(req):
        assert req.url.host == host
        if req.url.path == "/api/show":
            assert b"fictional fixture" not in req.content
            return httpx.Response(200, json={"model_info": {}})
        payload = {"message": {"content": '{"ready":true}'}} if name == "ollama" else {
            "choices": [{"message": {"content": '{"ready":true}'}}]}
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(providers.httpx, "Client", lambda **kwargs: real_client(
        **kwargs, transport=httpx.MockTransport(request)))
    assert service.generate("system", "fictional fixture") == {"ready": True}


def test_ollama_remote_alias_is_rejected_before_transcript_is_sent(monkeypatch):
    with pytest.raises(providers.ProviderError, match="locally installed"):
        providers.configure("ollama", "large-model:cloud")
    service = providers.configure("ollama", "renamed-model")
    real_client = httpx.Client

    def request(req):
        assert req.url.path == "/api/show"
        assert b"private lecture" not in req.content
        return httpx.Response(200, json={"model_info": {}, "remote_model": "remote-alias"})

    monkeypatch.setattr(providers.httpx, "Client", lambda **kwargs: real_client(
        **kwargs, transport=httpx.MockTransport(request)))
    with pytest.raises(providers.ProviderError, match="locally installed"):
        service.generate("system", "private lecture")


def test_hybrid_context_includes_adjacent_segments(tmp_path, monkeypatch):
    items = [
        evidence("Previous heading", 1, 0), evidence("An index stores keys for lookup", 2, 13),
        evidence("Those entries point to their rows", 3, 26), evidence("Later research section", 4, 39),
    ]
    ref = [{"id": row["segment_id"], "text": row["original"], "start": row["start"], "end": row["end"],
            "uncertain": False} for row in items]
    (tmp_path / "transcript.faiss").touch()
    (tmp_path / "index-key").write_text(generative.retrieval.index_key(ref), encoding="ascii")
    monkeypatch.setattr(generative.retrieval, "retrieve", lambda *args: [items[-1]])
    sources, mode = generative.context(tmp_path, items, "What does the index store?")
    assert {source["segment_id"] for source in sources} == {1, 2, 3, 4}
    assert mode == "Hybrid retrieval"


def test_report_retries_empty_valid_responses_and_marks_uncited_ranges(monkeypatch):
    items = [evidence(f"Gateway {identity} routes requests.", identity, identity * 30) for identity in range(1, 4)]
    monkeypatch.setattr(generative, "windows", lambda *_args, **_kwargs: ([item] for item in items))
    calls = []

    def summarize(_provider, window, _language, _kind, _corrections, *, compact=False):
        source = window[0]
        identifier = source["segment_id"]
        calls.append((identifier, compact))
        notes = []
        if compact and identifier != 2:
            notes = [{"title": "Gateway", "paragraph": "The gateway is where incoming requests are routed.",
                      "kind": "concept", "sources": [source]}]
        return {"notes": notes, "corrections": []}

    monkeypatch.setattr(generative, "summarize_window", summarize)
    monkeypatch.setattr(generative, "make_overview", lambda *_: ("Gateway", []))
    result = generative.report(None, items, "en", "lecture", False, [], lambda *_: None)
    assert calls == [(identity, compact) for identity in range(1, 4) for compact in (False, True)]
    assert result["coverage"]["processed_segments"] == 3
    assert result["coverage"]["cited_segments"] == 2
    assert result["coverage"]["uncited_windows"] == [{"start": 60, "end": 72}]


def test_local_map_batches_cover_all_windows_without_equating_review_to_citation(monkeypatch):
    items = [evidence(f"The gateway routes requests to device {identity}.", identity, identity * 30)
             for identity in range(1, 8)]
    monkeypatch.setattr(generative, "windows", lambda *_args, **_kwargs: ([item] for item in items))
    calls = []

    def summarize(_provider, sources, *_args, **_kwargs):
        calls.append([source["segment_id"] for source in sources])
        selected = sources[0]
        return {"notes": [{"title": "Gateway", "paragraph": selected["text"], "kind": "concept",
                           "sources": [selected]}], "corrections": []}

    monkeypatch.setattr(generative, "summarize_window", summarize)
    monkeypatch.setattr(generative, "make_overview", lambda *_: ("Gateway", []))
    provider = type("LocalProviderFixture", (), {"name": "local"})()
    result = generative.report(provider, items, "en", "lecture", False, [], lambda *_: None)
    assert calls == [[1, 2, 3], [4, 5, 6], [7]]
    assert result["coverage"]["processed_segments"] == 7
    assert result["coverage"]["cited_segments"] == 3
    assert len(result["coverage"]["uncited_windows"]) == 4


def test_assistant_retries_unsubstantiated_answer_with_narrower_context():
    class FixtureProvider:
        def generate(self, system, user, **kwargs):
            if "one direct sentence" in user:
                return {"answer": "An index stores searchable keys to find matching rows.", "source_ids": [1]}
            return {"answer": "An index stores searchable keys. It encrypts the database when attackers log in, and then",
                    "source_ids": [1]}

    items = [evidence("An index stores searchable keys to find matching rows.")]
    items.extend(evidence("The teacher moves to a different topic.", identifier, identifier * 20)
                 for identifier in range(2, 5))
    result = generative.answer(FixtureProvider(), items, "What does an index store?", "en", "Hybrid retrieval")
    assert result["answer"] == "An index stores searchable keys to find matching rows."
    assert result["sources"] == items[:1]


def test_stable_ids_and_multilingual_citation_repair():
    sources = [evidence("The index stores keys to find matching rows.", identity=466, start=44)]
    registry = generative.cite_ids(sources)
    assert list(registry) == [466]
    assert generative.cited([466, 999], registry) == []
    reply = "Index keys matching rows dhoondne mein madad karti hain."
    assert generative.uses_roman_urdu(reply)
    assert generative.aligned(reply, [], registry) == sources
    assert not generative.aligned("The index reveals 45 passwords.", [], registry)
    assert not generative.grounded("The index encrypts matching rows.", sources)
    assert not generative.grounded("An index blocks rows from access.", [
        evidence("The index allows rows to be accessed."),
    ])


def test_json_recovery_and_mixed_valid_mcqs():
    raw = '```json\n{"cards":[{"question":"First","answer":"One"}]}\n```'
    assert providers.decode_json(raw, collection="cards")["cards"][0]["answer"] == "One"
    raw = '{"cards":[{"question":"First","answer":"One"},{"question":'
    assert len(providers.decode_json(raw, collection="cards")["cards"]) == 1
    assert providers.decode_json('{"cards":[{"answer":"One,}"}],}', collection="cards")
    rows = {306: evidence("An index stores searchable keys to locate matching records.", identity=306)}
    good = {"question": "What does an index store?", "answer": "Searchable keys",
            "explanation": "An index stores searchable keys to locate matching records.",
            "choices": ["Users", "Searchable keys", "Passwords", "Sessions"], "source_ids": [306]}
    received = {"cards": [{**good, "source_ids": [784]}, good,
                          {**good, "choices": ["Searchable keys"] * 4}, {"question": "Missing fields?"}]}
    cards = generative.decode_cards(received, rows, "mcq", "en", "medium", "Databases")
    assert len(cards) == 1 and cards[0]["answer_index"] == 1


def test_whole_and_mixed_topic_retrieval(tmp_path):
    rows = [
        evidence("A database index finds matching keys.", 601, 0),
        evidence("Replication keeps additional copies available.", 602, 30),
        evidence("Backups protect archived records.", 603, 60),
    ]
    sources, method = generative.context(tmp_path, rows, "Explain this lecture in simple Roman Urdu.")
    assert len(sources) == 3 and "across" in method
    sources, method = generative.context(tmp_path, rows, "Teacher ne replication ke bare mein kya bataya?")
    assert sources[0]["segment_id"] == 602 and method == "Keyword retrieval"
    assert generative.context(tmp_path, rows, "How do penguins fly?")[0] == []


def test_empty_assistant_and_general_knowledge_are_separate():
    class FixtureProvider:
        def generate(self, *_args, **_kwargs):
            return {"general_knowledge": "An optional explanation."}

    without = generative.answer(FixtureProvider(), [], "Explain tides", "en", "No matching transcript")
    assert without["quality"] == "insufficient" and not without["answer"]
    with_extra = generative.answer(FixtureProvider(), [], "Explain tides", "en", "No matching transcript", general=True)
    assert with_extra["general_knowledge"] and not with_extra["sources"]


def test_provider_timeout_and_missing_model(monkeypatch):
    monkeypatch.setenv("MM_LOCAL_LLM_URL", "http://127.0.0.1:8086")
    real_client = httpx.Client
    provider = providers.configure("local", "missing")
    def unavailable(request):
        return httpx.Response(404, request=request)
    monkeypatch.setattr(providers.httpx, "Client", lambda **kwargs: real_client(
        **kwargs, transport=httpx.MockTransport(unavailable)))
    with pytest.raises(providers.ProviderError, match="could not find"):
        provider.generate("system", "request")
    calls = []
    def timed_out(request):
        calls.append(request.url.path)
        raise httpx.ReadTimeout("fixture")
    monkeypatch.setattr(providers.httpx, "Client", lambda **kwargs: real_client(
        **kwargs, transport=httpx.MockTransport(timed_out)))
    monkeypatch.setattr(providers.trace, "pause", lambda *_: None)
    with pytest.raises(providers.ProviderError, match="did not respond"):
        provider.generate("system", "request")
    assert len(calls) == 3


def test_local_stream_finish_and_cancellation(monkeypatch):
    first = {"choices": [{"delta": {"content": '{"answer":"yes"}'}}]}
    last = {"choices": [{"finish_reason": "stop"}], "usage": {"prompt_tokens": 10}}
    payload = f"data: {json.dumps(first)}\n\ndata: {json.dumps(last)}\n\ndata: [DONE]\n\n"
    def reply(request):
        assert b'"stream":true' in request.content
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text=payload)
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        result = providers.local_completion(client, "http://localhost/v1/chat/completions", {}, {})
        assert result.json()["usage"]["prompt_tokens"] == 10
        assert providers.decode_json(result.json()["choices"][0]["message"]["content"]) == {"answer": "yes"}
        def interrupt():
            raise InterruptedError
        monkeypatch.setattr(providers.trace, "check", interrupt)
        with pytest.raises(InterruptedError):
            providers.local_completion(client, "http://localhost/v1/chat/completions", {}, {})


def test_generation_jobs_reuse_transcript_isolate_languages_and_cache(tmp_path, monkeypatch):
    calls, requests = [], []
    second_card = False
    monkeypatch.setattr(media, "prepare", lambda *_: 16)

    def transcribe(*args):
        calls.append("ASR")
        return [{"start": 2.0, "end": 11.0, "text": "An index stores keys so the database can find matching rows."}], "en"

    def generate(self, system, user, tokens=600, schema=None):
        requests.append(system)
        if schema and "cards" in schema["properties"]:
            paragraph = "An index stores keys so the database can find matching rows."
            if second_card:
                card = {"question": "What can the database find with keys?", "answer": "matching rows",
                        "choices": ["matching rows", "ports", "hosts", "services"]}
            else:
                card = {"question": "What does the index store?", "answer": "keys",
                        "choices": ["roles", "keys", "passwords", "sessions"]}
            return {"cards": [{**card, "explanation": paragraph, "source_ids": [1]}]}
        if system.endswith(generative.LANGUAGES["roman"]):
            paragraph = "Index keys database ko matching rows dhoondne mein madad karti hain."
        else:
            paragraph = "The database stores index keys to locate matching rows efficiently."
        if '"overview"' in user:
            return {"title": "Index lookup", "overview": [{"paragraph": paragraph, "note_ids": [1]}]}
        return {"notes": [{"title": "Index keys", "kind": "concept", "source_ids": [1],
                           "paragraph": paragraph}]}

    monkeypatch.setattr(media, "transcribe", transcribe)
    monkeypatch.setattr(providers.Provider, "generate", generate)
    with TestClient(create_app(tmp_path), base_url="http://localhost") as client:
        created = client.post("/api/v1/meetings", files={"file": ("lesson.wav", b"audio")},
                              data={"title": "Lesson", "meeting_date": "2026-12-17", "content_type": "lecture"})
        path = f"/api/v1/meetings/{created.json()['id']}"
        wait_status(client, path, "ready")
        first = client.get(path + "/transcript?output_language=original").json()
        assert client.post(path + "/generations", json={"provider": "openai"}).status_code == 422
        endpoint = path + "/generations"
        results = []
        paragraphs = {}
        for language in ("mixed", "roman", "en"):
            options = {"provider": "ollama", "model": "fake", "language": language}
            response = client.post(endpoint, json=options)
            assert response.status_code == 202
            identifier = response.json()["id"]
            for _ in range(100):
                record = client.get(f"{endpoint}/{identifier}").json()
                if record["status"] not in {"queued", "running"}:
                    break
                import time
                time.sleep(0.03)
            assert record["status"] == "ready", record
            assert record["result"]["topics"][0]["notes"][0]["sources"][0]["start"] == 2.0
            paragraphs[language] = record["result"]["topics"][0]["notes"][0]["paragraph"]
            assert client.post(endpoint, json=options).json()["id"] == identifier
            assert client.get(f"{endpoint}/{identifier}/download").status_code == 200
            results.append(identifier)
        assert len(set(results)) == 3 and len(requests) == 6 and len(set(requests)) == 3
        assert paragraphs["roman"] != paragraphs["en"] and generative.uses_roman_urdu(paragraphs["roman"])
        study = client.post(endpoint, json={"provider": "ollama", "purpose": "study", "study_kind": "mcq",
                                           "language": "en", "count": 2}).json()["id"]
        def study_record():
            import time
            for _ in range(100):
                record = client.get(f"{endpoint}/{study}").json()
                if record["status"] not in {"queued", "running"}:
                    return record
                time.sleep(0.03)
            pytest.fail("Study job did not finish")
        partial = study_record()
        assert partial["status"] == "partial" and partial["processed"] == 1
        assert partial["diagnostics"]["rejections"]["duplicate_study_question"]
        second_card = True
        assert client.post(f"{endpoint}/{study}/retry", json={}).status_code == 202
        complete = study_record()
        assert complete["status"] == "ready" and complete["processed"] == 2
        assert [card["answer"] for card in complete["result"]["cards"]] == ["keys", "matching rows"]
        assert client.get(f"{endpoint}/{study}/study.csv").status_code == 200
        assert calls == ["ASR"]
        assert client.get(path + "/transcript?output_language=original").json() == first
        assert not (Path(tmp_path) / path.rsplit("/", 1)[1] / "transcript.faiss").exists()
