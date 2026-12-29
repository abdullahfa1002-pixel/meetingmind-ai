import os
from datetime import date as CalendarDate
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint, create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
STORAGE = (ROOT / os.getenv("MM_STORAGE", "storage")).resolve()
MAX_UPLOAD = int(os.getenv("MM_MAX_UPLOAD_MB", "250")) * 1024**2


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Base(DeclarativeBase):
    pass


class Meeting(Base):
    __tablename__ = "meetings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: uuid4().hex)
    title: Mapped[str]
    date: Mapped[CalendarDate] = mapped_column(index=True)
    participants: Mapped[list] = mapped_column(JSON, default=list)
    language: Mapped[str | None]
    requested_language: Mapped[str]
    processing_mode: Mapped[str] = mapped_column(default="balanced")
    content_type: Mapped[str] = mapped_column(default="auto")
    output_language: Mapped[str] = mapped_column(default="mixed")
    media_hash: Mapped[str | None] = mapped_column(index=True)
    transcription_key: Mapped[str | None]
    duration: Mapped[float] = mapped_column(default=0)
    demo: Mapped[bool] = mapped_column(default=False)
    media: Mapped[str | None]
    created_at: Mapped[str] = mapped_column(default=now)


class MeetingRecord:
    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)


class Segment(MeetingRecord, Base):
    __tablename__ = "transcript_segments"
    ordinal: Mapped[int]
    start: Mapped[float]
    end: Mapped[float]
    text: Mapped[str]
    roman: Mapped[str | None]
    source_language: Mapped[str | None]
    uncertain: Mapped[bool] = mapped_column(default=False)


class Summary(MeetingRecord, Base):
    __tablename__ = "meeting_summaries"
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), unique=True)
    text: Mapped[str]
    mode: Mapped[str]
    topics: Mapped[list] = mapped_column(JSON)
    highlights: Mapped[list] = mapped_column(JSON)
    questions: Mapped[list] = mapped_column(JSON)
    next_meeting: Mapped[list] = mapped_column(JSON)
    structured: Mapped[dict | None] = mapped_column(JSON)
    analysis_key: Mapped[str | None]


class Task(MeetingRecord, Base):
    __tablename__ = "action_items"
    title: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    assignee: Mapped[str | None]
    deadline: Mapped[CalendarDate | None] = mapped_column(index=True)
    deadline_text: Mapped[str | None]
    start_date: Mapped[CalendarDate | None]
    start_text: Mapped[str | None]
    priority: Mapped[str] = mapped_column(default="Normal")
    status: Mapped[str] = mapped_column(index=True, default="Pending")
    evidence: Mapped[dict | None] = mapped_column(JSON)
    generated: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[str] = mapped_column(default=now)


class Decision(MeetingRecord, Base):
    __tablename__ = "decisions"
    evidence: Mapped[dict] = mapped_column(JSON)


class Keyword(MeetingRecord, Base):
    __tablename__ = "keywords"
    term: Mapped[str]
    count: Mapped[int]


class Chat(MeetingRecord, Base):
    __tablename__ = "chat_messages"
    question: Mapped[str]
    answer: Mapped[str]
    evidence: Mapped[list] = mapped_column(JSON)
    mode: Mapped[str]
    created_at: Mapped[str] = mapped_column(default=now)


class Generation(MeetingRecord, Base):
    __tablename__ = "generations"
    __table_args__ = (UniqueConstraint("meeting_id", "cache_key"),)
    cache_key: Mapped[str]
    revision: Mapped[str]
    config: Mapped[dict] = mapped_column(JSON)
    consent: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(default="queued", index=True)
    error: Mapped[str | None]
    partial: Mapped[list] = mapped_column(JSON, default=list)
    result: Mapped[dict | None] = mapped_column(JSON)
    processed: Mapped[int] = mapped_column(default=0)
    total: Mapped[int] = mapped_column(default=0)
    elapsed: Mapped[float] = mapped_column(default=0)
    stage: Mapped[str | None]
    diagnostics: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(default=now)


class Job(Base):
    __tablename__ = "processing_jobs"
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(index=True, default="queued")
    stage: Mapped[str] = mapped_column(default="Queued")
    kind: Mapped[str] = mapped_column(default="recording")
    error: Mapped[str | None]
    updated_at: Mapped[str] = mapped_column(default=now, onupdate=now)
    started_at: Mapped[str | None]
    elapsed: Mapped[float] = mapped_column(default=0)
    timings: Mapped[dict | None] = mapped_column(JSON)
    cancel_requested: Mapped[bool] = mapped_column(default=False)


class Settings(Base):
    __tablename__ = "application_settings"
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    language: Mapped[str] = mapped_column(default="auto")
    whisper_model: Mapped[str] = mapped_column(default="base")
    device: Mapped[str] = mapped_column(default="auto")
    assistant_model: Mapped[str] = mapped_column(default="extractive")


def make_engine(directory: Path):
    engine = create_engine(f"sqlite:///{directory / 'meetingmind.sqlite3'}")

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute("PRAGMA journal_mode=WAL")

    return engine


def initialize(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    engine = make_engine(directory)
    Base.metadata.create_all(engine)
    # Existing installations use SQLite create_all. Add the upgrade columns in place.
    columns = {
        "meetings": {"processing_mode": "TEXT NOT NULL DEFAULT 'balanced'", "content_type": "TEXT NOT NULL DEFAULT 'auto'",
                     "output_language": "TEXT NOT NULL DEFAULT 'mixed'", "media_hash": "TEXT",
                     "transcription_key": "TEXT"},
        "transcript_segments": {"roman": "TEXT", "source_language": "TEXT", "uncertain": "BOOLEAN NOT NULL DEFAULT 0"},
        "meeting_summaries": {"structured": "JSON", "analysis_key": "TEXT"},
        "action_items": {"start_date": "DATE", "start_text": "TEXT"},
        "processing_jobs": {"started_at": "TEXT", "elapsed": "FLOAT NOT NULL DEFAULT 0",
                            "timings": "JSON", "cancel_requested": "BOOLEAN NOT NULL DEFAULT 0"},
        "generations": {"stage": "TEXT", "diagnostics": "JSON"},
    }
    with engine.begin() as connection:
        inspector = inspect(connection)
        for table, additions in columns.items():
            present = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in additions.items():
                if name not in present:
                    connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_meetings_media_hash ON meetings (media_hash)")
    sessions = sessionmaker(engine, expire_on_commit=False)
    with sessions.begin() as session:
        if session.get(Settings, 1) is None:
            session.add(Settings())
    return sessions


def record(row) -> dict:
    return {column.key: getattr(row, column.key) for column in row.__table__.columns}
