from datetime import date, timedelta

from sqlalchemy import delete, select

from .db import Decision, Job, Keyword, Meeting, Segment, Summary, Task
from .worker import transcript

TRANSCRIPT = [
    "We reviewed frontend navigation and accessibility for the university capstone.",
    "Ali will finish the dashboard layout by Friday.",
    "Sara will implement the backend upload endpoint by next Monday.",
    "Hina will prepare the dataset and document consent by next Tuesday.",
    "We decided to store recordings locally and use SQLite for meeting metadata.",
    "How will we evaluate transcription quality in noisy rooms?",
    "The next meeting is next Wednesday at 2 PM in the computer lab.",
]


def seed(session):
    current = session.scalar(select(Meeting).filter_by(demo=True))
    if current:
        return current.id
    today = date.today()
    meeting = Meeting(title="Capstone project kickoff", date=today, duration=56, language="en",
                      requested_language="en", demo=True, participants=["Ali", "Sara", "Hina"])
    session.add(meeting)
    session.flush()
    identifier = meeting.id
    session.add_all(Segment(meeting_id=identifier, ordinal=i, start=i*8, end=(i+1)*8, text=text)
                    for i, text in enumerate(TRANSCRIPT))
    session.flush()
    sources = transcript(session, identifier)
    session.add_all([Job(meeting_id=identifier, status="ready", stage="Ready", kind="analysis"),
                     Decision(meeting_id=identifier, evidence=sources[4]),
                     Summary(meeting_id=identifier, text="The capstone team divided frontend, backend and dataset work. "
                             "They selected local recording storage and SQLite, and scheduled their next check-in.",
                             mode="Demo · sample summary", topics=["Frontend", "Backend", "Dataset preparation"],
                             highlights=[sources[0], sources[4]], questions=[sources[5]], next_meeting=[sources[6]])])
    for term in ["dashboard", "backend", "dataset", "SQLite"]:
        session.add(Keyword(meeting_id=identifier, term=term, count=1))
    for index, (person, work, weekday, expression) in enumerate([
        ("Ali", "Finish the dashboard layout", 4, "Friday"),
        ("Sara", "Implement the backend upload endpoint", 0, "next Monday"),
        ("Hina", "Prepare the dataset and document consent", 1, "next Tuesday"),
    ], start=1):
        deadline = today + timedelta(days=(weekday - today.weekday()) % 7 or 7)
        session.add(Task(meeting_id=identifier, title=work, assignee=person, deadline=deadline,
                         deadline_text=expression, evidence=sources[index]))
    return identifier


def reset(session):
    session.execute(delete(Meeting).filter_by(demo=True))
