from datetime import date as CalendarDate
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Language = Literal["auto", "en", "ur", "mixed"]
OutputLanguage = Literal["mixed", "roman", "en", "original"]
ProcessingMode = Literal["fast", "balanced", "high"]
ContentType = Literal["auto", "meeting", "lecture", "conversation"]
Status = Literal["Pending", "In Progress", "Completed"]
Priority = Literal["Low", "Normal", "High"]


class MeetingInput(BaseModel):
    title: Title
    date: CalendarDate
    participants: list[Title] = Field(default_factory=list, max_length=50)
    language: Language = "auto"
    processing_mode: ProcessingMode = "balanced"
    content_type: ContentType = "auto"
    output_language: OutputLanguage = "mixed"


class Rename(BaseModel):
    content_type: ContentType | None = None
    title: Title | None = None
    output_language: OutputLanguage | None = None


class TaskInput(BaseModel):
    title: Title
    description: str = Field(default="", max_length=4000)
    assignee: Title | None = None
    deadline: CalendarDate | None = None
    start_date: CalendarDate | None = None
    priority: Priority = "Normal"
    status: Status = "Pending"


class TaskStatus(BaseModel):
    status: Status


class TranscriptEdit(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]
    output_language: OutputLanguage | None = None


class GenerationRequest(BaseModel):
    provider: Literal["groq", "gemini", "openai", "ollama", "local"]
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120,
                                            pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")] | None = None
    language: Literal["mixed", "roman", "en"] = "mixed"
    purpose: Literal["report", "assistant", "study"] = "report"
    allow_external: bool = False
    corrections: bool = False
    general_knowledge: bool = False
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    study_kind: Literal["mcq", "short questions", "long questions", "flashcards",
                        "exam revision notes", "concept explanation", "true/false", "quiz"] = "short questions"
    count: int = Field(default=3, ge=1, le=20)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    previous_id: int | None = Field(default=None, ge=1)
    retry_missing: bool = False


class SettingsInput(BaseModel):
    language: Language = "auto"
    whisper_model: Literal["tiny", "base", "small", "medium"] = "base"
    device: Literal["cpu", "auto", "cuda"] = "cpu"
    assistant_model: Literal["extractive", "flan-t5-small"] = "extractive"


class GenerationRetry(BaseModel):
    allow_external: bool = False
