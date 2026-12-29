import logging
import hashlib
import os
import shutil
from asyncio import to_thread
from collections import Counter
from contextlib import asynccontextmanager
from datetime import date, timedelta
from importlib.util import find_spec
from pathlib import Path
from threading import RLock
from time import perf_counter
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import defer
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import demo, generation_jobs, generative, language as output, minutes, providers, reports, retrieval
from .db import (MAX_UPLOAD, STORAGE, Chat, Decision, Generation, Job, Keyword, Meeting, Segment, Settings,
                 Summary, Task, initialize, record)
from .deployment import Deployment
from .languages import SPEECH_LANGUAGES, URDU_VIEWS, source_options
from .media import SUPPORTED, cpu_threads
from .resources import under_memory_pressure
from .schemas import (ContentType, GenerationRequest, GenerationRetry, MeetingInput, OutputLanguage, ProcessingMode, Question, Rename, SettingsInput,
                      TaskInput, TaskStatus, TranscriptEdit)
from .worker import Worker, transcript

PREFIX = "/api/v1"


def require(session, model, key):
    row = session.get(model, key)
    if row is None:
        raise HTTPException(404, "Record not found.")
    return row


def available(session, meeting_id):
    job = require(session, Job, meeting_id)
    if job.status in {"queued", "running"}:
        raise HTTPException(409, "Wait for processing to finish before making this change.")
    return job


def queue(job, kind=None):
    job.status, job.stage, job.error = "queued", "Queued", None
    job.cancel_requested, job.started_at = False, None
    if kind is not None:
        job.kind = kind
        job.elapsed, job.timings = 0, None
    return record(job)


def rows(session, model, meeting_id):
    return session.scalars(select(model).filter_by(meeting_id=meeting_id).order_by(model.id)).all()


def create_app(storage=STORAGE, run_worker=True, max_upload=MAX_UPLOAD):
    storage = Path(storage).resolve()
    lock = RLock()
    deployment = Deployment.load(run_worker)

    @asynccontextmanager
    async def lifespan(app):
        app.state.sessions = initialize(storage)
        worker = Worker(app.state.sessions, storage, lock)
        app.state.worker = worker
        if run_worker:
            worker.start()
        try:
            yield
        finally:
            await to_thread(worker.close)
            app.state.sessions.kw["bind"].dispose()

    private = deployment.production
    app = FastAPI(title="MeetingMind AI", version="1.0.0", lifespan=lifespan,
                  openapi_url=None if private else "/openapi.json", redoc_url=None if private else "/redoc")

    @app.middleware("http")
    async def check_upload(request: Request, call_next):
        origin = request.headers.get("origin")
        path = request.url.path
        if request.method in {"POST", "PUT", "DELETE", "PATCH"} and origin and origin not in deployment.origins:
            return JSONResponse({"detail": "Request origin is not allowed."}, 403)
        if private and path.startswith("/api/") and path not in {f"{PREFIX}/health", f"{PREFIX}/ready"} and not deployment.signed_in(request):
            return JSONResponse({"detail": "Sign in to the private MeetingMind workspace."}, 401,
                                headers={"Cache-Control": "no-store"})
        if request.method == "POST" and path.rstrip("/") == f"{PREFIX}/meetings":
            length = request.headers.get("content-length", "")
            if not length.isdecimal():
                return JSONResponse({"detail": "Upload requires a Content-Length header."}, 411)
            if int(length) > max_upload + 65536:
                return JSONResponse({"detail": "Recording exceeds the upload limit."}, 413)
        response = await call_next(request)
        if private and path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(CORSMiddleware, allow_origins=sorted(deployment.origins), allow_credentials=private,
                       allow_methods=["GET", "HEAD", "POST", "PATCH", "PUT", "DELETE"],
                       allow_headers=["Content-Type", "Range"])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=deployment.hosts)

    if private:
        @app.get("/access", include_in_schema=False)
        def sign_in(request: Request):
            return deployment.sign_in(request)

    def get_session(request: Request):
        with request.app.state.sessions() as session:
            yield session

    def get_settings(session):
        return require(session, Settings, 1)

    def render(meeting, data, policy=None):
        selected = policy or meeting.output_language
        if meeting.language and meeting.language not in URDU_VIEWS and selected != "original":
            selected = "original"
        try:
            translations = output.translate(output.translation_texts(data), storage / meeting.id) if selected == "en" else {}
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            logging.getLogger(__name__).exception("Local English translation unavailable")
            raise HTTPException(503, "English translation is unavailable. Check the local model setup or choose Roman Urdu.") from error
        return output.present(data, selected, translations, meeting.participants)

    def workspace_services(request):
        try:
            with request.app.state.sessions() as session:
                database = "connected" if session.scalar(select(Settings.id).limit(1)) is not None else "unavailable"
        except SQLAlchemyError:
            recording_log.warning("Workspace readiness database probe failed")
            database = "unavailable"
        worker = "disabled" if not run_worker else "running" if request.app.state.worker.thread.is_alive() else "unavailable"
        return database, worker

    recording_log = logging.getLogger(__name__)

    @app.get(f"{PREFIX}/health")
    @app.get(f"{PREFIX}/ready")
    def health(request: Request):
        database, worker = workspace_services(request)
        ready = database == "connected" and worker != "unavailable"
        return JSONResponse({"status": "ok" if ready else "unavailable"}, status_code=200 if ready else 503,
                            headers={"Cache-Control": "no-store"})

    @app.get(f"{PREFIX}/services")
    def services(request: Request):
        database, worker = workspace_services(request)
        installed = shutil.which("ffmpeg") and shutil.which("ffprobe") and find_spec("faster_whisper")
        configured = any(item["configured"] for item in providers.catalog() if item["id"] != "ollama"
                         or os.getenv("MM_OLLAMA_URL"))
        return {"database": database, "worker": worker, "transcription": "installed" if installed else "unavailable",
                "generation": "configured · unverified" if configured else "not configured"}

    @app.get(f"{PREFIX}/settings")
    def settings(session=Depends(get_session)):
        return {**record(get_settings(session)), "storage": str(storage), "max_upload": max_upload,
                "cpu_threads": cpu_threads(), "source_languages": source_options(),
                "generation_languages": [{"id": key, "label": label} for key, label in SPEECH_LANGUAGES.items()]}

    @app.put(f"{PREFIX}/settings")
    def save_settings(body: SettingsInput, session=Depends(get_session)):
        settings_row = get_settings(session)
        for key, value in body.model_dump().items():
            setattr(settings_row, key, value)
        session.commit()
        return record(settings_row)

    @app.get(f"{PREFIX}/dashboard")
    def dashboard(session=Depends(get_session)):
        total, duration = session.execute(select(func.count(Meeting.id), func.sum(Meeting.duration))).one()
        counts = dict(session.execute(select(Task.status, func.count()).group_by(Task.status)).all())
        recordings, recorded_duration = session.execute(select(
            func.count(Meeting.id), func.sum(Meeting.duration)).where(Meeting.media.is_not(None))).one()
        extracted = dict(session.execute(select(Task.status, func.count()).where(
            Task.generated.is_(True)).group_by(Task.status)).all())
        newest = session.execute(select(Meeting, Job).join(Job).order_by(
            Meeting.created_at.desc(), Meeting.id).limit(5)).all()
        months = Counter()
        for meeting_date, count in session.execute(select(Meeting.date, func.count()).group_by(Meeting.date)):
            months[meeting_date.strftime("%Y-%m")] += count
        today = date.today()
        activity = []
        for offset in range(5, -1, -1):
            month = today.year * 12 + today.month - 1 - offset
            key = f"{month // 12:04}-{month % 12 + 1:02}"
            activity.append({"month": key, "count": months[key]})
        upcoming = session.scalars(select(Task).where(Task.deadline >= today, Task.status != "Completed")
                                   .order_by(Task.deadline, Task.id).limit(5)).all()
        monday = today - timedelta(days=today.weekday())
        daily = dict(session.execute(select(Meeting.date, func.sum(Meeting.duration)).where(
            Meeting.date.between(monday, today), Meeting.demo.is_(False)).group_by(Meeting.date)).all())
        job_counts = dict(session.execute(select(Job.status, func.count()).join(Meeting).where(
            Meeting.media.is_not(None)).group_by(Job.status)).all())
        language_counts = dict(session.execute(select(Meeting.language, func.count()).where(
            Meeting.media.is_not(None), Meeting.language.is_not(None)).group_by(Meeting.language)).all())
        category = func.coalesce(Summary.structured["content_type"].as_string(), Meeting.content_type)
        categories = dict(session.execute(select(category, func.count()).select_from(Meeting).outerjoin(
            Summary, Meeting.id == Summary.meeting_id).where(Meeting.media.is_not(None)).group_by(category)).all())
        processing = [dict(title=item.title, seconds=(job.timings or {}).get("speech_recognition"))
                      for item, job in reversed(newest) if item.media and (job.timings or {}).get("speech_recognition") is not None]
        return dict(total=total, duration=duration or 0, counts=counts, activity=activity,
                    recordings=recordings, recorded_duration=recorded_duration or 0, extracted=extracted,
                    summary_count=session.scalar(select(func.count(Summary.id)).join(Meeting).where(Meeting.demo.is_(False))),
                    job_counts=job_counts, language_counts=language_counts, categories=categories, processing=processing,
                    week=[daily.get(monday + timedelta(days=offset), 0) or 0 for offset in range(7)],
                    recent=[{**record(item), "job": record(job)} for item, job in newest],
                    upcoming=[record(item) for item in upcoming])

    @app.get(f"{PREFIX}/dashboard/search")
    def dashboard_search(q: str = Query(min_length=2, max_length=100), session=Depends(get_session)):
        term = q.strip()
        if len(term) < 2:
            return []
        matches = []
        for model, field, tab, label in (
            (Meeting, Meeting.title, "overview", "Meeting"),
            (Segment, Segment.text, "transcript", "Transcript"),
            (Decision, Decision.evidence["text"].as_string(), "decisions", "Decision"),
            (Task, Task.title, "tasks", "Task"),
        ):
            for item, title in session.execute(select(model, field).where(
                    field.icontains(term, autoescape=True)).order_by(model.id.desc()).limit(4)):
                matches.append(dict(id=str(item.id), title=title, label=label, tab=tab,
                                    meeting_id=item.id if model is Meeting else item.meeting_id))
        return matches

    @app.get(f"{PREFIX}/meetings")
    def meetings(q: str = "", status: str = "", start: date | None = None, end: date | None = None,
                 recorded: bool = False, content_type: ContentType | None = None,
                 sort: Literal["newest", "oldest", "duration"] = "newest",
                 offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=100),
                 session=Depends(get_session)):
        statement = select(Meeting, Job).join(Job)
        if recorded:
            statement = statement.where(Meeting.media.is_not(None))
        if content_type:
            statement = statement.outerjoin(Summary, Meeting.id == Summary.meeting_id).where(
                func.coalesce(Summary.structured["content_type"].as_string(), Meeting.content_type) == content_type)
        if q:
            statement = statement.where(Meeting.title.icontains(q, autoescape=True))
        if status:
            statement = statement.where(Job.status == status)
        if start:
            statement = statement.where(Meeting.date >= start)
        if end:
            statement = statement.where(Meeting.date <= end)
        order = {"newest": Meeting.date.desc(), "oldest": Meeting.date, "duration": Meeting.duration.desc()}
        page = session.execute(statement.order_by(order[sort], Meeting.id).offset(offset).limit(limit + 1)).all()
        return {"items": [{**record(item), "job": record(job)} for item, job in page[:limit]],
                "more": len(page) > limit}

    @app.post(f"{PREFIX}/meetings", status_code=202)
    def upload(file: UploadFile = File(), title: str = Form(), meeting_date: date = Form(),
               participants: str = Form(""), language: str = Form(""),
               processing_mode: ProcessingMode = Form("balanced"), output_language: OutputLanguage = Form("mixed"),
               content_type: ContentType = Form("auto"),
               session=Depends(get_session)):
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in SUPPORTED:
            raise HTTPException(415, "Choose a supported audio or video format.")
        if not file.size:
            raise HTTPException(422, "The recording is empty.")
        if file.size > max_upload:
            raise HTTPException(413, "Recording exceeds the upload limit.")
        try:
            form = MeetingInput(title=title, date=meeting_date, language=language or get_settings(session).language,
                                processing_mode=processing_mode, output_language=output_language, content_type=content_type,
                                participants=[name.strip() for name in participants.split(",") if name.strip()])
        except ValidationError as error:
            raise HTTPException(422, "Check the meeting title, language and participant names.") from error
        identifier = uuid4().hex
        folder = storage / identifier
        folder.mkdir()
        filename = "recording" + suffix
        try:
            digest = hashlib.sha256()
            with (folder / filename).open("wb") as target:
                while chunk := file.file.read(1024**2):
                    digest.update(chunk)
                    target.write(chunk)
            session.add(Meeting(id=identifier, title=form.title, date=form.date, participants=form.participants,
                                requested_language=form.language, media=filename, processing_mode=form.processing_mode,
                                output_language=form.output_language, content_type=form.content_type, media_hash=digest.hexdigest()))
            session.flush()
            session.add(Job(meeting_id=identifier))
            session.commit()
        except Exception:
            shutil.rmtree(folder)
            raise
        return {"id": identifier}

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}")
    def details(meeting_id: str, output_language: OutputLanguage | None = None, session=Depends(get_session)):
        meeting = require(session, Meeting, meeting_id)
        summary = session.scalar(select(Summary).filter_by(meeting_id=meeting_id))
        insights = {"summary": record(summary) if summary else None,
                    "tasks": [record(task) for task in rows(session, Task, meeting_id)],
                    "decisions": [record(item) for item in rows(session, Decision, meeting_id)]}
        return {**record(meeting), "job": record(require(session, Job, meeting_id)),
                **render(meeting, insights, output_language),
                "keywords": [record(item) for item in rows(session, Keyword, meeting_id)]}

    @app.patch(f"{PREFIX}/meetings/{{meeting_id}}")
    def rename(meeting_id: str, body: Rename, session=Depends(get_session)):
        with lock:
            meeting = require(session, Meeting, meeting_id)
            if body.content_type and body.content_type != meeting.content_type:
                if meeting.demo:
                    raise HTTPException(409, "Demo content type is fixed.")
                job = available(session, meeting_id)
                if transcript(session, meeting_id):
                    queue(job, "analysis")
            for key, value in body.model_dump(exclude_none=True).items():
                setattr(meeting, key, value)
            session.commit()
        return record(meeting)

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/revision")
    def revision(meeting_id: str, output_language: OutputLanguage | None = None, session=Depends(get_session)):
        meeting = require(session, Meeting, meeting_id)
        summary = session.scalar(select(Summary).filter_by(meeting_id=meeting_id))
        structured = summary.structured if summary else None
        if not structured or structured.get("content_type") != "lecture":
            raise HTTPException(409, "Revision is available for completed lecture reports.")
        return render(meeting, minutes.revision(structured), output_language)

    @app.get(f"{PREFIX}/generation/providers")
    def generation_providers():
        return providers.catalog()

    @app.get(f"{PREFIX}/generation/providers/{{provider_name}}/models")
    def generation_models(provider_name: str):
        try:
            return providers.discover(provider_name)
        except providers.ProviderError as error:
            raise HTTPException(503, str(error)) from error

    def generation_type(meeting, session):
        if meeting.content_type != "auto":
            return meeting.content_type
        summary = session.scalar(select(Summary).filter_by(meeting_id=meeting.id))
        return ((summary.structured or {}).get("content_type") if summary else None) or "meeting"

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/generations")
    def generations(meeting_id: str, purpose: Literal["report", "assistant", "study"] = "report",
                    session=Depends(get_session)):
        meeting = require(session, Meeting, meeting_id)
        revision = generation_jobs.fingerprint(transcript(session, meeting_id))
        kind = generation_type(meeting, session)
        runs = session.scalars(select(Generation).filter_by(meeting_id=meeting_id, revision=revision).where(
            Generation.config["purpose"].as_string() == purpose,
            Generation.config["content_type"].as_string() == kind,
        ).options(defer(Generation.partial), defer(Generation.result)).order_by(Generation.id.desc()).limit(20))
        return [generation_jobs.public(run) for run in runs]

    @app.post(f"{PREFIX}/meetings/{{meeting_id}}/generations", status_code=202)
    def generate(meeting_id: str, body: GenerationRequest, session=Depends(get_session)):
        try:
            provider = providers.configure(body.provider, body.model, consent=body.allow_external)
        except providers.ProviderError as error:
            raise HTTPException(422, str(error)) from error
        with lock:
            meeting = require(session, Meeting, meeting_id)
            if require(session, Job, meeting_id).status != "ready":
                raise HTTPException(409, "Wait for transcript analysis before requesting generation.")
            segments = transcript(session, meeting_id)
            if not any(item["text"].strip() for item in segments):
                raise HTTPException(409, "This meeting has no usable transcript.")
            kind = generation_type(meeting, session)
            if body.purpose == "study" and kind != "lecture":
                raise HTTPException(409, "Study tools are available for lecture reports.")
            if body.purpose == "assistant" and len(body.prompt) < 3:
                raise HTTPException(422, "Enter a question to ask about the transcript.")
            config = body.model_dump(exclude={"allow_external", "retry_missing"})
            config.update(model=provider.model, content_type=kind)
            if body.purpose != "study":
                config.update(study_kind="", count=0, difficulty="")
            if body.purpose != "assistant":
                config["previous_id"] = None
            revision = generation_jobs.fingerprint(segments)
            if config["previous_id"]:
                previous = session.get(Generation, config["previous_id"])
                if (not previous or previous.meeting_id != meeting.id or previous.revision != revision
                        or previous.config["purpose"] != "assistant" or previous.status not in {"ready", "partial"}):
                    raise HTTPException(422, "Choose a previous answer from this transcript for the follow-up.")
            key = generation_jobs.cache_key(revision, config)
            run = session.scalar(select(Generation).filter_by(meeting_id=meeting_id, cache_key=key))
            if run is None:
                run = Generation(meeting_id=meeting.id, revision=revision, cache_key=key, config=config,
                                 consent=body.allow_external)
                session.add(run)
            elif run.status in {"failed", "cancelled"}:
                run.status, run.stage, run.error, run.consent = "queued", "Queued to retry", None, body.allow_external
            elif (run.status == "partial" and body.retry_missing and
                  (body.purpose == "report" or body.purpose == "study" and run.processed < body.count)):
                run.status, run.stage, run.error, run.consent = "queued", "Queued to retry", None, body.allow_external
            session.commit()
            return generation_jobs.public(run, include_result=True)

    def meeting_generation(session, meeting_id, run_id):
        meeting = require(session, Meeting, meeting_id)
        run = require(session, Generation, run_id)
        if run.meeting_id != meeting.id:
            raise HTTPException(404, "Generation not found.")
        return meeting, run

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/generations/{{run_id}}")
    def get_generation(meeting_id: str, run_id: int, session=Depends(get_session)):
        meeting, run = meeting_generation(session, meeting_id, run_id)
        segments = transcript(session, meeting_id)
        if (run.revision != generation_jobs.fingerprint(segments)
                or run.config["content_type"] != generation_type(meeting, session)):
            raise HTTPException(409, "The transcript or content type changed. Generate a new version.")
        item = generation_jobs.public(run, include_result=True)
        if run.result and run.config["purpose"] == "report" and "topic_audit" not in run.result:
            item["result"] = {**run.result, "topic_audit": generative.audit_topics(
                generative.as_evidence(segments, meeting.participants), run.result["topics"])}
        return item

    @app.post(f"{PREFIX}/meetings/{{meeting_id}}/generations/{{run_id}}/cancel")
    def cancel_generation(meeting_id: str, run_id: int, session=Depends(get_session)):
        with lock:
            _, run = meeting_generation(session, meeting_id, run_id)
            if run.status in {"queued", "running"}:
                run.status, run.stage, run.error = "cancelled", "Cancelled", None
                session.commit()
            return generation_jobs.public(run)

    @app.post(f"{PREFIX}/meetings/{{meeting_id}}/generations/{{run_id}}/retry", status_code=202)
    def retry_generation(meeting_id: str, run_id: int, body: GenerationRetry, session=Depends(get_session)):
        with lock:
            meeting, run = meeting_generation(session, meeting_id, run_id)
            if generation_jobs.fingerprint(transcript(session, meeting_id)) != run.revision or (
                    generation_type(meeting, session) != run.config["content_type"]):
                raise HTTPException(409, "The transcript or content type changed. Generate a new version.")
            if run.cache_key != generation_jobs.cache_key(run.revision, run.config):
                raise HTTPException(409, "This run used an earlier pipeline. Generate again with the current checks.")
            try:
                providers.configure(run.config["provider"], run.config["model"], consent=body.allow_external)
            except providers.ProviderError as error:
                raise HTTPException(422, str(error)) from error
            can_resume = run.config["purpose"] != "study" or run.processed < run.total
            if run.status in {"failed", "cancelled", "partial"} and can_resume:
                run.status, run.stage, run.error, run.consent = "queued", "Queued to retry", None, body.allow_external
                session.commit()
            return generation_jobs.public(run, include_result=True)

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/generations/{{run_id}}/download")
    def download_generation(meeting_id: str, run_id: int, session=Depends(get_session)):
        current = get_generation(meeting_id, run_id, session)
        if current["status"] not in {"ready", "partial"} or current["purpose"] != "report":
            raise HTTPException(409, "The generative report is not ready for export.")
        result = current["result"]
        lines = [result["title"], f"Generative report | {current['provider']} | {current['model']} | {current['language']}", ""]

        def paragraph(item):
            lines.extend([item["paragraph"], "Sources " + ", ".join(reports.timestamp(source["start"])
                                                                     for source in item["sources"]), ""])

        for item in result["overview"]:
            paragraph(item)
        for topic in result["topics"]:
            lines.extend(["", topic["title"]])
            for item in topic["notes"]:
                paragraph(item)
        if result["coverage"]["uncited_windows"]:
            lines.extend(["", "Transcript ranges without validated notes"])
            lines.extend(f"{reports.timestamp(item['start'])} to {reports.timestamp(item['end'])}"
                         for item in result["coverage"]["uncited_windows"])
        if result["corrections"]:
            lines.extend(["", "Suggested corrections for audio review"])
            lines.extend(f"{reports.timestamp(item['source']['start'])} {item['original_phrase']} → "
                         f"{item['replacement']} | {item['reason']}" for item in result["corrections"])
        return Response("\ufeff" + "\n".join(lines), media_type="text/plain",
                        headers={"Content-Disposition": f'attachment; filename="generative-notes-{run_id}.txt"'})

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/generations/{{run_id}}/study.csv")
    def download_study(meeting_id: str, run_id: int, session=Depends(get_session)):
        from csv import writer
        from io import StringIO

        current = get_generation(meeting_id, run_id, session)
        cards = (current["result"] or {}).get("cards")
        if not cards or current["purpose"] != "study":
            raise HTTPException(409, "There is no study material to export.")
        stream = StringIO()
        output = writer(stream)
        output.writerow(["Question", "Options", "Answer", "Explanation", "Difficulty", "Topic", "Origin", "Sources"])
        def cell(value):
            text = str(value)
            return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text
        for card in cards:
            output.writerow([cell(value) for value in (
                card["question"], " | ".join(card["choices"]), card["answer"], card.get("explanation", ""),
                card.get("difficulty", ""), card.get("topic", ""), card.get("origin", "generated"),
                ", ".join(reports.timestamp(source["start"]) for source in card["sources"]))])
        return Response("\ufeff" + stream.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="study-{run_id}.csv"'})

    @app.post(f"{PREFIX}/meetings/{{meeting_id}}/prepare-search")
    def prepare_search(meeting_id: str, session=Depends(get_session)):
        with lock:
            meeting = require(session, Meeting, meeting_id)
            job = require(session, Job, meeting_id)
            if meeting.demo or job.status != "ready":
                return {"status": "unavailable"}
            if session.scalar(select(Job.meeting_id).where(Job.status.in_(["queued", "running"])).limit(1)):
                return {"status": "deferred"}
            if under_memory_pressure():
                from .media import urdu_whisper, whisper
                from .resources import memory_snapshot

                whisper.cache_clear()
                urdu_whisper.cache_clear()
                index = storage / meeting.id / "transcript.faiss"
                if not index.is_file() and memory_snapshot()["system_ram_percent"] > 88:
                    return {"status": "deferred"}
            try:
                built = retrieval.ensure_index(storage / meeting.id, transcript(session, meeting_id))
            except Exception as error:
                logging.getLogger(__name__).exception("Search index preparation failed")
                raise HTTPException(503, "Semantic index could not be prepared.") from error
            if built:
                job.timings = {**(job.timings or {}), **built}
                session.commit()
            return {"status": "ready"}

    @app.delete(f"{PREFIX}/meetings/{{meeting_id}}", status_code=204)
    def remove(meeting_id: str, session=Depends(get_session)):
        with lock:
            meeting = require(session, Meeting, meeting_id)
            job = require(session, Job, meeting_id)
            if job.status == "running":
                raise HTTPException(409, "Wait for the running job before deleting this meeting.")
            with output.TRANSLATION_LOCK:
                folder = storage / meeting.id
                if folder.is_dir():
                    try:
                        shutil.rmtree(folder)
                    except OSError as error:
                        raise HTTPException(409, "Close any playback and retry deletion.") from error
            session.delete(meeting)
            session.commit()

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/status")
    def status(meeting_id: str, session=Depends(get_session)):
        return record(require(session, Job, meeting_id))

    @app.post(f"{PREFIX}/meetings/{{meeting_id}}/retry", status_code=202)
    def retry(meeting_id: str, session=Depends(get_session)):
        with lock:
            job = require(session, Job, meeting_id)
            if job.status not in {"failed", "cancelled"}:
                raise HTTPException(409, "Only failed or cancelled jobs can be retried.")
            result = queue(job)
            session.commit()
        return result

    @app.post(f"{PREFIX}/meetings/{{meeting_id}}/cancel", status_code=202)
    def cancel(meeting_id: str, session=Depends(get_session)):
        with lock:
            job = require(session, Job, meeting_id)
            if job.status == "queued":
                job.status, job.stage = "cancelled", "Cancelled"
            elif job.status == "running":
                job.cancel_requested = True
            else:
                raise HTTPException(409, "This job is already finished.")
            session.commit()
        return record(job)

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/audio")
    def audio(meeting_id: str, session=Depends(get_session)):
        meeting = require(session, Meeting, meeting_id)
        path = storage / meeting.id / "audio.wav"
        if not path.is_file():
            raise HTTPException(404, "Processed audio is unavailable.")
        return FileResponse(path, media_type="audio/wav")

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/transcript")
    def get_transcript(meeting_id: str, output_language: OutputLanguage | None = None, session=Depends(get_session)):
        meeting = require(session, Meeting, meeting_id)
        return render(meeting, [{**item, "original": item["text"]} for item in transcript(session, meeting_id)],
                      output_language)

    @app.patch(f"{PREFIX}/meetings/{{meeting_id}}/transcript/{{segment_id}}")
    def edit_transcript(meeting_id: str, segment_id: int, body: TranscriptEdit, session=Depends(get_session)):
        with lock:
            job = available(session, meeting_id)
            segment = require(session, Segment, segment_id)
            if segment.meeting_id != meeting_id:
                raise HTTPException(404, "Segment not found.")
            if require(session, Meeting, meeting_id).demo:
                raise HTTPException(409, "Demo transcripts are read-only.")
            segment.text = body.text
            segment.roman = None
            segment.uncertain = False
            require(session, Meeting, meeting_id).transcription_key = None
            job.status, job.stage = "edited", "Transcript edited"
            session.commit()
        return record(segment)

    @app.post(f"{PREFIX}/meetings/{{meeting_id}}/regenerate", status_code=202)
    def regenerate(meeting_id: str, session=Depends(get_session)):
        with lock:
            job = available(session, meeting_id)
            if require(session, Meeting, meeting_id).demo or not transcript(session, meeting_id):
                raise HTTPException(409, "A real transcript is required to regenerate analysis.")
            result = queue(job, "analysis")
            session.commit()
        return result

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/decisions")
    def decisions(meeting_id: str, output_language: OutputLanguage | None = None, session=Depends(get_session)):
        meeting = require(session, Meeting, meeting_id)
        return render(meeting, [record(item) for item in rows(session, Decision, meeting_id)], output_language)

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/keywords")
    def keywords(meeting_id: str, session=Depends(get_session)):
        require(session, Meeting, meeting_id)
        return [record(item) for item in rows(session, Keyword, meeting_id)]

    @app.get(f"{PREFIX}/tasks")
    def tasks(q: str = "", status: str = "", overdue: bool = False,
              sort: Literal["deadline", "newest"] = "deadline", session=Depends(get_session)):
        query = select(Task)
        if q:
            query = query.where(or_(Task.title.icontains(q, autoescape=True), Task.assignee.icontains(q, autoescape=True)))
        if status:
            query = query.where(Task.status == status)
        if overdue:
            query = query.where(Task.deadline < date.today(), Task.status != "Completed")
        order = [Task.deadline.is_(None), Task.deadline] if sort == "deadline" else [Task.id.desc()]
        return [record(item) for item in session.scalars(query.order_by(*order, Task.id))]

    @app.post(f"{PREFIX}/meetings/{{meeting_id}}/tasks", status_code=201)
    def add_task(meeting_id: str, body: TaskInput, session=Depends(get_session)):
        require(session, Meeting, meeting_id)
        task = Task(meeting_id=meeting_id, **body.model_dump())
        session.add(task)
        session.commit()
        return record(task)

    @app.put(f"{PREFIX}/tasks/{{task_id}}")
    def edit_task(task_id: int, body: TaskInput, session=Depends(get_session)):
        with lock:
            task = require(session, Task, task_id)
            available(session, task.meeting_id)
            if task.deadline != body.deadline:
                task.deadline_text = None
            values = body.model_dump()
            if "start_date" not in body.model_fields_set:
                values.pop("start_date")
            elif task.start_date != body.start_date:
                task.start_text = None
            for key, value in values.items():
                setattr(task, key, value)
            task.generated = False
            session.commit()
        return record(task)

    @app.patch(f"{PREFIX}/tasks/{{task_id}}")
    def task_status(task_id: int, body: TaskStatus, session=Depends(get_session)):
        with lock:
            task = require(session, Task, task_id)
            available(session, task.meeting_id)
            task.status, task.generated = body.status, False
            session.commit()
        return record(task)

    @app.delete(f"{PREFIX}/tasks/{{task_id}}", status_code=204)
    def delete_task(task_id: int, session=Depends(get_session)):
        with lock:
            task = require(session, Task, task_id)
            available(session, task.meeting_id)
            session.delete(task)
            session.commit()

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/chat")
    def history(meeting_id: str, output_language: OutputLanguage | None = None, session=Depends(get_session)):
        meeting = require(session, Meeting, meeting_id)
        messages = [record(item) for item in rows(session, Chat, meeting_id)]
        return render(meeting, messages, output_language) if output_language else messages

    @app.post(f"{PREFIX}/meetings/{{meeting_id}}/chat")
    def chat(meeting_id: str, body: Question, session=Depends(get_session)):
        with lock:
            meeting = require(session, Meeting, meeting_id)
            job = require(session, Job, meeting_id)
            if job.status != "ready":
                raise HTTPException(409, "A current meeting analysis is required.")
            segments = transcript(session, meeting_id)
            sample = retrieval.chunks(segments) if meeting.demo else None
            assistant = get_settings(session).assistant_model
            saved_summary = session.scalar(select(Summary).filter_by(meeting_id=meeting_id))
            grounded = None
            if saved_summary and saved_summary.structured:
                grounded = retrieval.structured_evidence(
                    body.question, saved_summary.structured, rows(session, Task, meeting_id),
                    [item.evidence for item in rows(session, Decision, meeting_id)])
            preference = body.output_language
            reply_language = ("roman" if preference in {"mixed", "roman"} else preference
                              if preference == "en" else output.question_language(body.question))
            if not meeting.demo and grounded is None and session.scalar(
                select(Job.meeting_id).where(Job.status == "running").limit(1)
            ):
                raise HTTPException(409, "Semantic search will be available when the current processing job finishes.")
            try:
                if not meeting.demo and grounded is None:
                    stages = retrieval.ensure_index(storage / meeting.id, segments)
                    if stages:
                        job.timings = {**(job.timings or {}), **stages}
                answer, sources, mode = retrieval.answer(
                    storage / meeting.id, body.question, assistant, sample, grounded, reply_language)
            except Exception as error:
                logging.getLogger(__name__).exception("Assistant retrieval failed")
                raise HTTPException(503, "Assistant models or semantic index unavailable. Check server logs.") from error
            if preference is None:
                preference = reply_language
            sources = [{
                **item, "roman": item["text"], "text": rendered["text"],
            } for item, rendered in zip(sources, render(meeting, sources, preference))]
            message = Chat(meeting_id=meeting_id, question=body.question, answer=answer, evidence=sources, mode=mode)
            session.add(message)
            session.commit()
        return record(message)

    @app.get(f"{PREFIX}/meetings/{{meeting_id}}/export/{{format}}")
    def export(meeting_id: str, format: Literal["pdf", "txt", "srt", "csv", "minutes"],
               output_language: OutputLanguage | None = None, include_transcript: bool = False,
               view: Literal["quick", "detailed", "complete"] = "complete",
               study_run: int | None = None,
               session=Depends(get_session)):
        meeting = require(session, Meeting, meeting_id)
        if format in {"pdf", "minutes"}:
            started = perf_counter()
            summary = session.scalar(select(Summary).filter_by(meeting_id=meeting_id))
            report = render(meeting, {
                "summary": record(summary) if summary else None,
                "tasks": [record(item) for item in rows(session, Task, meeting_id)],
                "decisions": [record(item) for item in rows(session, Decision, meeting_id)],
                "transcript": transcript(session, meeting_id) if include_transcript else [],
            }, output_language)
            if format == "pdf":
                cards = []
                if study_run is not None:
                    _, run = meeting_generation(session, meeting_id, study_run)
                    if (run.config["purpose"] != "study" or run.status not in {"partial", "ready"} or
                            run.revision != generation_jobs.fingerprint(transcript(session, meeting_id))):
                        raise HTTPException(409, "Select study materials generated from the current transcript.")
                    cards = (run.result or {}).get("cards", [])
                content = reports.pdf(meeting, **report, view=view, study_cards=cards)
                mime = "application/pdf"
            else:
                content = reports.minutes_text(meeting, **report, view=view)
                mime = "text/plain"
            logging.getLogger(__name__).info("meeting=%s stage=%s_report seconds=%.3f", meeting.id,
                                             format, perf_counter() - started)
        elif format == "csv":
            tasks = render(meeting, [record(item) for item in rows(session, Task, meeting_id)], output_language)
            content = "\ufeff" + reports.task_csv(tasks)
            mime = "text/csv"
        else:
            segments = render(meeting, transcript(session, meeting_id), output_language)
            if format == "srt":
                content = "\n\n".join(f"{i}\n{reports.timestamp(s['start'], True)} --> "
                                       f"{reports.timestamp(s['end'], True)}\n{s['text']}"
                                       for i, s in enumerate(segments, 1)) + "\n"
            else:
                content = "\n".join(f"[{reports.timestamp(s['start'])}] {s['text']}" for s in segments)
            mime = "text/plain"
        return Response(content, media_type=mime,
                        headers={"Content-Disposition": f'attachment; filename="meeting-{meeting.id}.{format if format != "minutes" else "txt"}"'})

    @app.post(f"{PREFIX}/demo", status_code=201)
    def seed_demo(session=Depends(get_session)):
        with lock:
            identifier = demo.seed(session)
            session.commit()
        return {"id": identifier}

    @app.delete(f"{PREFIX}/demo", status_code=204)
    def reset_demo(session=Depends(get_session)):
        with lock:
            demo.reset(session)
            session.commit()

    if frontend := os.getenv("MM_FRONTEND_DIR"):
        dist = Path(frontend)
        if not (dist / "index.html").is_file():
            raise RuntimeError("MM_FRONTEND_DIR must contain a built MeetingMind frontend.")
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="frontend-assets")

        @app.get("/{page:path}", include_in_schema=False)
        def frontend_page(page: str):
            if page == "api" or page.startswith("api/"):
                raise HTTPException(404)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
