import hashlib
import json
import logging
import os
import shutil
from contextlib import contextmanager
from threading import Event, Thread
from time import perf_counter

from sqlalchemy import delete, select, update

from . import analysis, generation_jobs, media, minutes, retrieval
from .db import Decision, Generation, Job, Keyword, Meeting, Segment, Settings, Summary, Task, now, record
from .language import translator
from .resources import memory_snapshot, under_memory_pressure
from .roman import romanize

LOGGER = logging.getLogger(__name__)


def transcript(session, meeting_id):
    return [record(row) for row in session.scalars(
        select(Segment).filter_by(meeting_id=meeting_id).order_by(Segment.ordinal)
    )]


class Worker:
    def __init__(self, sessions, storage, lock):
        self.sessions = sessions
        self.storage = storage
        self.lock = lock
        self.stop = Event()
        self.thread = Thread(target=self.run, daemon=True, name="meetingmind-processing")

    def start(self):
        with self.sessions.begin() as session:
            session.execute(update(Job).where(Job.status == "running", Job.cancel_requested.is_(True)).values(
                status="cancelled", stage="Cancelled", cancel_requested=False))
            session.execute(update(Job).where(Job.status == "running").values(
                status="queued", stage="Queued after restart", error=None))
            session.execute(update(Generation).where(Generation.status == "running").values(status="queued", error=None))
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join(timeout=5)

    def run(self):
        while not self.stop.is_set():
            generation_id = None
            with self.lock, self.sessions.begin() as session:
                job = session.scalars(select(Job).filter_by(status="queued").order_by(Job.updated_at)).first()
                if job:
                    job.status = "running"
                    job.started_at = now()
                else:
                    generation = session.scalar(select(Generation).filter_by(status="queued").order_by(Generation.id))
                    if generation:
                        generation.status = "running"
                        generation_id = generation.id
            if job is None:
                if generation_id is None:
                    self.stop.wait(0.15)
                else:
                    if under_memory_pressure():
                        media.whisper.cache_clear()
                        media.urdu_whisper.cache_clear()
                        translator.cache_clear()
                    generation_jobs.perform(self, generation_id)
                continue
            try:
                self.process(job.meeting_id, job.kind)
            except media.Cancelled:
                with self.sessions.begin() as session:
                    job = session.get(Job, job.meeting_id)
                    job.status, job.stage, job.cancel_requested = "cancelled", "Cancelled", False
            except Exception as error:
                LOGGER.exception("Meeting processing failed during job %s", job.meeting_id)
                with self.sessions.begin() as session:
                    failed = session.get(Job, job.meeting_id)
                    failed.status = "failed"
                    failed.cancel_requested = False
                    failed.error = (str(error) if isinstance(error, media.MediaError) else
                                    f"Processing failed during {failed.stage.lower()}. "
                                    "Check installed AI packages, connectivity to the model hub and server logs.")

    def stage(self, meeting_id, stage):
        with self.sessions.begin() as session:
            session.get(Job, meeting_id).stage = stage

    def checkpoint(self, meeting_id):
        with self.sessions() as session:
            if session.get(Job, meeting_id).cancel_requested:
                raise media.Cancelled()

    @contextmanager
    def timed(self, meeting_id, label, timings, stage=None):
        if stage:
            self.stage(meeting_id, stage)
        self.checkpoint(meeting_id)
        started = perf_counter()
        try:
            yield
        finally:
            seconds = perf_counter() - started
            timings[label] = round(seconds, 3)
            memory = memory_snapshot()
            timings["process_peak_mib"] = max(timings.get("process_peak_mib", 0), memory["process_peak_mib"])
            timings["system_ram_percent"] = max(timings.get("system_ram_percent", 0), memory["system_ram_percent"])
            LOGGER.info("meeting=%s stage=%s seconds=%.3f", meeting_id, label, seconds)
            with self.sessions.begin() as session:
                job = session.get(Job, meeting_id)
                job.elapsed += seconds
                job.started_at = now()
                job.timings = dict(timings)

    def process(self, meeting_id, kind):
        folder = self.storage / meeting_id
        with self.sessions() as session:
            meeting = session.get(Meeting, meeting_id)
            settings = session.get(Settings, 1)
            timings = dict(session.get(Job, meeting_id).timings or {})
        checkpoint = lambda: self.checkpoint(meeting_id)
        if kind == "recording":
            self.recording(meeting, settings, folder, timings, checkpoint)
        with self.timed(meeting_id, "database_read", timings):
            with self.sessions() as session:
                segments = transcript(session, meeting_id)
                previous = session.scalar(select(Summary).filter_by(meeting_id=meeting_id))
        if not segments:
            raise media.MediaError("The meeting has no transcript segments to analyze.")
        key = digest(["structured-notes-v1", meeting.processing_mode, meeting.content_type,
                      str(meeting.date), meeting.participants,
                      [(item["start"], item["end"], item["text"], item["uncertain"]) for item in segments]])
        if previous and previous.analysis_key == key:
            self.stage(meeting_id, "Reusing analysis")
            self.finish(meeting_id)
            return
        with self.timed(meeting_id, "romanization", timings, "Preparing Roman Urdu"):
            evidence = list(analysis.sentences(segments, meeting.participants))
        kind = minutes.detect_type(evidence) if meeting.content_type == "auto" else meeting.content_type
        with self.timed(meeting_id, "extraction", timings, "Extracting action items and topics"):
            tasks, decisions, keywords, questions, upcoming, highlights = analysis.extract(
                segments, meeting.participants, meeting.date,
                lambda: self.stage(meeting_id, "Identifying decisions and deadlines") if kind == "meeting" else None,
                timings, evidence, meeting=kind == "meeting")
        with self.timed(meeting_id, "summarization", timings, "Building structured report"):
            structured = minutes.compile_report(
                evidence, decisions, questions, upcoming, meeting.processing_mode, checkpoint,
                [task["evidence"] for task in tasks], content_type=kind, keywords=keywords)
            summary = structured["overview"]
        with self.timed(meeting_id, "database_write", timings, "Saving meeting report"):
            self.save(meeting, key, summary, structured, tasks, decisions, keywords, questions, upcoming, highlights)
        self.finish(meeting_id)

    def recording(self, meeting, settings, folder, timings, checkpoint):
        meeting_id = meeting.id
        clip = folder / "audio.wav"
        name, beam = media.profile(settings, meeting.processing_mode)
        config = digest(["whisper-v7", name, beam, meeting.requested_language, settings.device])
        with self.sessions() as session:
            cached = session.scalar(select(Meeting).where(
                Meeting.id != meeting_id, Meeting.media_hash == meeting.media_hash,
                Meeting.transcription_key == config,
            )) if meeting.media_hash else None
            cached_segments = transcript(session, cached.id) if cached else []
        if not clip.is_file() or not meeting.duration:
            with self.timed(meeting_id, "media_preprocessing", timings, "Preparing audio"):
                clip.unlink(missing_ok=True)
                reused = False
                if cached_segments and cached.duration:
                    try:
                        cached_clip = self.storage / cached.id / "audio.wav"
                        try:
                            os.link(cached_clip, clip)
                        except OSError:
                            shutil.copyfile(cached_clip, clip)
                        meeting.duration, reused = cached.duration, True
                    except OSError:
                        clip.unlink(missing_ok=True)
                if not reused:
                    meeting.duration = media.prepare(folder / meeting.media, clip)
                with self.sessions.begin() as session:
                    session.get(Meeting, meeting_id).duration = meeting.duration
        if cached_segments:
            self.stage(meeting_id, "Reusing transcription")
            segments = [{key: item[key] for key in ("start", "end", "text", "uncertain", "source_language")} for item in cached_segments]
            language = cached.language
            timings["transcription_cache_hit"] = True
        else:
            analysis.seq2seq.cache_clear()
            if under_memory_pressure():
                retrieval.encoder.cache_clear()
                translator.cache_clear()
            with self.timed(meeting_id, "transcription_total", timings, "Transcribing speech"):
                segments, language = media.transcribe(
                    clip, meeting.requested_language, settings, meeting.processing_mode, timings, checkpoint)
            timings["speech_recognition"] = round(max(0, timings["transcription_total"] - timings.get("model_loading", 0)), 3)
            LOGGER.info("meeting=%s model_seconds=%s speech_seconds=%s", meeting_id,
                        timings.get("model_loading"), timings["speech_recognition"])
        with self.timed(meeting_id, "transcript_write", timings, "Saving original transcript"):
            segments = media.bounded_segments(segments, meeting.duration)
            with self.sessions.begin() as session:
                current = session.get(Meeting, meeting_id)
                current.language, current.transcription_key = language, config
                session.execute(delete(Segment).filter_by(meeting_id=meeting_id))
                session.add_all(Segment(meeting_id=meeting_id, ordinal=i, **item) for i, item in enumerate(segments))
                session.get(Job, meeting_id).kind = "analysis"

    def save(self, meeting, key, summary, structured, tasks, decisions, keywords, questions, upcoming, highlights):
        meeting_id = meeting.id
        with self.sessions.begin() as session:
            for model in (Summary, Decision, Keyword):
                session.execute(delete(model).filter_by(meeting_id=meeting_id))
            session.execute(delete(Task).filter_by(meeting_id=meeting_id, generated=True))
            existing = set(session.scalars(select(Task.title).filter_by(meeting_id=meeting_id)))
            session.add_all(Task(meeting_id=meeting_id, **item) for item in tasks if item["title"] not in existing)
            session.add_all(Decision(meeting_id=meeting_id, evidence=item) for item in decisions)
            session.add_all(Keyword(meeting_id=meeting_id, **item) for item in keywords)
            session.add(Summary(meeting_id=meeting_id, text=summary, mode="Structured extractive report",
                                topics=[item["term"] for item in keywords[:6]], highlights=highlights,
                                questions=questions, next_meeting=upcoming, structured=structured, analysis_key=key))
            for segment in session.scalars(select(Segment).filter_by(meeting_id=meeting_id)):
                segment.roman = romanize(segment.text, meeting.participants) if (
                    segment.source_language or meeting.language) in {"ur", "mixed", None} else segment.text

    def finish(self, meeting_id):
        with self.sessions.begin() as session:
            job = session.get(Job, meeting_id)
            job.status, job.stage, job.error, job.cancel_requested = "ready", "Ready", None, False


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
