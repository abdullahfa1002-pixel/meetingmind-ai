import csv
import io
import os
from datetime import date
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .roman import URDU
from .languages import SPEECH_LANGUAGES


def timestamp(seconds, srt=False):
    millis = round(seconds * 1000)
    hours, rest = divmod(millis, 3600000)
    minutes, rest = divmod(rest, 60000)
    secs, fraction = divmod(rest, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02}" + (f",{fraction:03}" if srt else "")


def task_csv(tasks):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Task", "Description", "Assignee", "Deadline", "Original deadline", "Start date",
                     "Original start date", "Priority", "Status"])
    for row in tasks:
        values = [str(row.get(key) or "") for key in ("title", "description", "assignee", "deadline",
                                                     "deadline_text", "start_date", "start_text", "priority", "status")]
        writer.writerow(["'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
                         for value in values])
    return buffer.getvalue()


def sections(summary, decisions, transcript):
    def quoted(items):
        return [f"[{timestamp(item['start'])}] {item['text']}" +
                (" [Review audio]" if item.get("uncertain") else "") for item in items]

    if summary:
        structured = summary.get("structured") or {}
        kind = structured.get("content_type", "meeting")
        yield "Quick summary", [summary["text"]]
        yield "Lecture title" if kind == "lecture" else "Content type", [
            structured.get("title") or "University lecture" if kind == "lecture" else kind.capitalize()]
        yield "Discussion topics", summary["topics"]
        if structured:
            if kind == "meeting":
                yield "Agenda", quoted(structured["agenda"])
            for section in structured["sections"]:
                label = " · ".join(section["topics"]) or "Discussion"
                yield f"Detailed discussion · {timestamp(section['start'])} · {label}", quoted(section["items"])
            if kind == "lecture":
                for label, field in [("Definitions", "definitions"), ("Explanations", "explanations"),
                                     ("Examples", "examples"), ("Revision notes and key takeaways", "takeaways")]:
                    yield label, quoted(structured.get(field, []))
            if kind == "interview":
                yield "Interview questions and responses", quoted(structured.get("interview_exchanges", []))
            yield "Complete discussion", quoted(structured["discussion"])
            yield "Problems and unresolved issues", quoted(structured["problems"])
            yield "Proposed solutions", quoted(structured["solutions"])
            yield "Conclusions", quoted(structured["conclusions"])
        yield "Questions raised", quoted(summary["questions"])
        if kind == "meeting":
            yield "Next meeting", quoted(summary["next_meeting"])
    if decisions:
        yield "Key decisions", quoted([row["evidence"] for row in decisions])
    if transcript:
        yield "Complete transcript", quoted(transcript)


def minutes_text(meeting, summary, tasks, decisions, transcript, view="complete"):
    items = [meeting.title, f"{meeting.date} | {timestamp(meeting.duration)} | {meeting.language or 'Unknown'}"]
    if view == "quick":
        return "\n".join([*items, "", "Quick summary", summary["text"] if summary else "Summary unavailable."])
    if view == "detailed":
        for name, values in sections(summary, decisions, ()):
            if values and (name.startswith("Detailed discussion") or name in {
                "Discussion topics", "Definitions", "Explanations", "Examples", "Revision notes and key takeaways",
            }):
                items.extend(["", name, *values])
        if len(items) == 2:
            items.extend(["", "Regenerate analysis to create a detailed summary."])
        return "\n".join(items)
    for name, values in sections(summary, decisions, transcript):
        if values:
            items.extend(["", name, *values])
    if tasks or not summary or (summary.get("structured") or {}).get("content_type", "meeting") == "meeting":
        items.extend(["", "Action items"])
    for task in tasks:
        items.append(f"{task['title']} | {task['assignee'] or 'Unassigned'} | "
                     f"Due {task['deadline'] or task['deadline_text'] or 'Not specified'} | "
                     f"Starts {task['start_date'] or task['start_text'] or 'Not specified'} | {task['status']}")
    return "\n".join(items)


@lru_cache(maxsize=4)
def script_font(configured):
    candidates = [configured, Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"]
    font = next((str(file) for file in candidates if file and Path(file).is_file()), None)
    if not font:
        return None
    name = "MeetingMindScript"
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, font))
    return name


class ScriptParagraph(Flowable):
    """Shape and order each visual line so original-script pages can wrap and split."""

    def __init__(self, text, style, font, lines=None):
        super().__init__()
        self.text, self.style, self.font = text, style, font
        self.lines = lines

    def wrap(self, width, _height):
        from arabic_reshaper import reshape
        from bidi.algorithm import get_display

        if self.lines is None:
            self.lines = []
            for paragraph in self.text.splitlines():
                current = ""
                for word in paragraph.split():
                    trial = (current + " " + word).strip()
                    measured = get_display(reshape(trial), base_dir="R")
                    if current and pdfmetrics.stringWidth(measured, self.font, self.style.fontSize) > width:
                        self.lines.append(get_display(reshape(current), base_dir="R"))
                        current = word
                    else:
                        current = trial
                self.lines.append(get_display(reshape(current), base_dir="R"))
        self.width, self.height = width, len(self.lines) * self.style.leading
        return self.width, self.height

    def split(self, width, height):
        self.wrap(width, height)
        count = int(height // self.style.leading)
        if count <= 0:
            return []
        return [ScriptParagraph(self.text, self.style, self.font, part)
                for part in (self.lines[:count], self.lines[count:]) if part]

    def draw(self):
        self.canv.setFont(self.font, self.style.fontSize)
        self.canv.setFillColor(self.style.textColor)
        baseline = self.height - self.style.fontSize
        for line in self.lines:
            self.canv.drawRightString(self.width, baseline, line)
            baseline -= self.style.leading


def pdf(meeting, summary, tasks, decisions, transcript=(), view="complete", study_cards=()):
    output = io.BytesIO()
    styles = getSampleStyleSheet()
    font = os.getenv("MM_PDF_FONT")
    if font and "MeetingMindBody" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("MeetingMindBody", font))
    body_font = "MeetingMindBody" if font else script_font(None)
    if body_font:
        styles["BodyText"].fontName = body_font
        styles["Title"].fontName = body_font
    styles["BodyText"].leading = 14
    styles["Title"].textColor = colors.HexColor("#201638")
    styles["Heading2"].textColor = colors.HexColor("#5044ad")

    def paragraph(value, style="BodyText"):
        if URDU.search(str(value)):
            if name := script_font(font):
                return ScriptParagraph(str(value), styles[style], name)
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), styles[style])

    document = SimpleDocTemplate(output, title=meeting.title, author="MeetingMind AI",
                                 subject=f"{view.capitalize()} recording report", topMargin=58, bottomMargin=60)
    story = [paragraph(f"MeetingMind AI · {view.capitalize()} report", "Heading2"), paragraph(meeting.title, "Title"),
             paragraph(f"{meeting.date}  |  {timestamp(meeting.duration)}  |  "
                            f"{ {**SPEECH_LANGUAGES, 'mixed': 'Mixed languages'}.get(meeting.language, meeting.language or 'Unknown') }"
                       f"  |  Generated {date.today()}")]
    if meeting.demo:
        story.append(paragraph("Demo meeting · illustrative data"))
    for heading, items in sections(summary, decisions, transcript):
        if view == "quick" and heading not in {"Quick summary", "Key decisions", "Complete transcript"}:
            continue
        if view == "detailed" and heading == "Complete discussion":
            continue
        if items:
            story.extend([Spacer(1, 8), paragraph(heading, "Heading2")])
            story.extend(paragraph(item) for item in items)
    show_tasks = tasks or not summary or (summary.get("structured") or {}).get("content_type", "meeting") == "meeting"
    if show_tasks:
        story.extend([Spacer(1, 8), paragraph("Action items", "Heading2")])
    rows = [[paragraph(cell) for cell in ["Task", "Owner", "Starts", "Deadline", "Status"]]]
    rows.extend([paragraph(value) for value in [
        task["title"], task["assignee"] or "Unassigned", task["start_date"] or task["start_text"] or "Not specified",
        task["deadline"] or task["deadline_text"] or "Not specified", task["status"]
    ]] for task in tasks)
    if tasks:
        table = LongTable(rows, colWidths=[154, 66, 68, 77, 75], repeatRows=1, splitInRow=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ece9fc")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#dddbea")),
        ]))
        story.append(table)
    elif show_tasks:
        story.append(paragraph("No action items recorded"))
    if study_cards:
        story.extend([Spacer(1, 12), paragraph("Study material", "Heading2")])
        for card in study_cards:
            story.append(paragraph(card["question"]))
            story.extend(paragraph(choice) for choice in card.get("choices", []))
            story.append(paragraph(f"Answer · {card['answer']}"))
            if card.get("explanation"):
                story.append(paragraph(card["explanation"]))
            sources = ", ".join(timestamp(source["start"]) for source in card.get("sources", []))
            if sources:
                story.append(paragraph(f"Transcript sources · {sources}"))
            story.append(Spacer(1, 7))

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.setStrokeColor(colors.HexColor("#d9d4e8"))
        canvas.line(72, 47, doc.pagesize[0] - 72, 47)
        canvas.drawRightString(doc.pagesize[0] - 72, 36, f"MeetingMind AI  /  {doc.page}")

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
