# MeetingMind AI

**Turn Conversations into Actions.**

[Open the MeetingMind AI beta](https://meetingmind-ai-tau.vercel.app/). The private workspace requires sign-in. See the [deployment guide](docs/DEPLOYMENT.md) for backend setup and availability.

MeetingMind AI is a local application for intelligent meeting summarization and automated action item extraction using NLP and speech recognition. Meeting decisions and follow-ups often get buried in recordings. MeetingMind turns uploaded audio or video into a searchable, timestamped transcript, a meeting summary, and editable action items linked to their source.

## What you can do

- Upload a recording in Fast, Balanced, or High Accuracy mode. Follow the current stage and elapsed time, and cancel or resume from the last saved checkpoint.
- Browse dashboard statistics computed from saved meetings and tasks.
- Review, search, edit, replay, and export timestamped transcripts. Toggle between original text and Roman Urdu, and regenerate insights without retranscribing.
- Review extracted decisions, questions, keywords, owners, deadlines, and next-meeting references.
- Create and manage action items across meetings, including overdue filtering.
- Choose Auto, Meeting, University lecture, or General conversation. Reports include a cited topic progression and a structured extractive overview. Lecture reports include definitions, explanations, examples and revision questions on demand.
- Read Quick Summary, Detailed Summary and complete notes from a shared analysis. Ask questions in English or Roman Urdu and inspect the timestamped evidence. Semantic indexing begins when the assistant opens and can defer during active transcription.
- Generate source-linked notes, lecture answers and on-demand study material with an optional LLM. Offline reports and the offline assistant stay available.
- Export PDF reports, TXT transcripts, SRT subtitles, and task CSVs.
- Explore a labeled sample meeting and reset its data from Settings.

## Requirements

Use Python **3.11**, Node.js **22** (at least 22.12), npm, and **FFmpeg** and **ffprobe** on your PATH. CPU-only operation is supported. An 8 GB laptop is a reasonable starting point for short recordings with Whisper Tiny or Base. Allow several GB of free disk space for dependencies, initial model downloads, SQLite, and recordings. The first model download requires internet access. Models run on-device after caching.

On Windows, install Python, Node.js and FFmpeg with winget if needed, then reopen PowerShell.

```powershell
winget install -e --id Python.Python.3.11
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Gyan.FFmpeg
ffmpeg -version
ffprobe -version
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
```

On macOS, install the prerequisites with `brew install python@3.11 node@22 ffmpeg` and place Node.js 22 on your PATH. On Debian/Ubuntu, install FFmpeg with `sudo apt install ffmpeg` and make Python 3.11 with venv support and Node.js 22 available through your distribution or preferred version manager.

```bash
python3.11 -m venv .meetingmind-venv
. .meetingmind-venv/bin/activate
python -m pip install -r backend/requirements-ai.txt
python -m pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
python -m scripts.init_db
npm --prefix frontend ci
```

Copy `.env.example` to `.env` to customize the defaults. Optional prefetch on Windows is `./.meetingmind-venv/Scripts/python.exe -m scripts.download_models --whisper base`. After activating the virtual environment on Linux or macOS, run `python -m scripts.download_models --whisper base`. Use `--search` for multilingual MiniLM, `--english` for local QuickMT Urdu-to-English, or `--assistant` for FLAN-T5. Existing installations can rerun setup to install the new text-processing dependencies. SQLite adds the new columns at startup.

## Run the app

Windows can use `powershell -ExecutionPolicy Bypass -File scripts/start.ps1` after setup. To run separate terminals on Windows:

```powershell
./.meetingmind-venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

```powershell
npm.cmd --prefix frontend run dev
```

With the virtual environment active on Linux or macOS:

```bash
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

```bash
npm --prefix frontend run dev
```

Open the [web app](http://127.0.0.1:5173), [Swagger API documentation](http://127.0.0.1:8000/docs), or [API health endpoint](http://127.0.0.1:8000/api/v1/health).

### Private production beta

The [deployment guide](docs/DEPLOYMENT.md) covers the single-owner access gate, Docker and HTTPS, persistent storage, optional Vercel frontend, and provider secrets. The deployment configuration leaves the local launcher unchanged. Keep production data and credentials out of Git. Run `python scripts/audit_release.py --staged` before publishing a release.

## Architecture

```mermaid
flowchart LR
    UI[React and Vite] --> API[FastAPI REST API]
    API --> SQL[(SQLite)]
    API --> Files[(Local recording storage)]
    SQL --> Queue[Background processing worker]
    Files --> Queue
    Queue --> Audio[FFmpeg and Faster-Whisper]
    Audio --> NLP[Roman Urdu, phrase ranking and evidence-linked reports]
    NLP --> SQL
    API --> Search[On-demand Sentence Transformers and FAISS]
    Search --> Files
    API --> Export[ReportLab and text exports]
```

The frontend uses TypeScript, React Router, TanStack Query, Axios, Tailwind CSS, Lucide, Recharts, and Framer Motion. The backend uses FastAPI, Pydantic, SQLAlchemy, and SQLite. A meeting owns its transcript segments, summary, tasks, decisions, keywords, chat messages, and processing job. Foreign keys cascade on deletion. Per-meeting directories hold the source recording, processed audio, and FAISS index.

| Path | Contents |
| --- | --- |
| `backend/app/` | API, SQLAlchemy models, worker, media, NLP, retrieval, exports |
| `backend/tests/` | API and processing tests |
| `frontend/src/` | Dashboard, management views, meeting workspace, shared controls |
| `scripts/` | Windows setup and startup, demo seeding, model prefetch, integration smoke |
| `docs/` | Architecture, API, pipeline, evaluation, user guide, and viva preparation |
| `storage/` | Runtime data and models, excluded from version control |

## Configuration

| Variable | Purpose |
| --- | --- |
| `MM_STORAGE` | Data directory, default `storage` |
| `MM_MODEL_DIR` | Model asset directory, default `storage/models` under the configured data directory |
| `MM_MAX_UPLOAD_MB` | Maximum recording size, default 250 MB |
| `MM_CPU_THREADS` | CPU threads for Whisper, translation and semantic embeddings, default up to four |
| `MM_ALLOWED_ORIGINS` | Comma-separated allowed browser origins |
| `MM_PDF_FONT` | Optional TrueType font file for Unicode coverage |

Balanced uses the configured multilingual Whisper model, Base by default. Fast uses Tiny with greedy decoding. High Accuracy uses Small, or Medium when configured, a beam of three and a lazily loaded Urdu-tuned Small checkpoint for Urdu regions. Use `--urdu` with the prefetch script to cache that checkpoint. All profiles use the same report coverage. Automatic transcription routes short voice-activity windows independently. English and Urdu also have explicit modes. Device selection in Settings applies to subsequent jobs. Automatic device selection tries compatible CUDA and falls back to CPU. Audio, transcripts and chat remain local. Model downloads contact Hugging Face for model assets.

**CPU measurements.** The Ryzen 5 PRO 5650U measurements selected four threads for Base INT8 with one worker, VAD, greedy decoding and no word-level timestamps. The processing timings panel includes the individual stages and RAM observations. Run `python -m scripts.quality_benchmark --meeting MEETING_ID` to compare a saved transcript without changing it. See [the measured comparison](PROGRESS.md).

**Output language.** Original Mixed and Roman Urdu both transliterate Urdu and keep existing English text. Original Transcript preserves the recognition stream or your edits. English adds local machine translation for Urdu passages. Passages with missing checked names, technical terms or dates are labeled for review and shown in Roman Urdu. Original-script PDF uses an available TrueType font with per-line shaping and bidirectional layout.

**Existing meetings.** In an old meeting, choose **Transcript → Regenerate analysis** to refresh the overview and keyword list. Changing **Content type** queues the same background analysis. Both use the saved transcript. If the old transcription omitted spoken Urdu, upload the recording again in Auto Detect / Mixed Urdu–English or Urdu mode to run the new recognition path.

## Testing

### Optional generative intelligence

Use **Generative Notes**, **AI Assistant**, or **Study Tools** in a completed recording. Configure the provider in the backend environment or an ignored `.env` file, then restart MeetingMind. The form lets you choose a model and a writing language. Changing those values creates a separately cached result.

| Provider | Backend configuration |
| --- | --- |
| OpenAI | `OPENAI_API_KEY` and optionally `MM_OPENAI_MODEL` |
| Groq | `GROQ_API_KEY` and optionally `MM_GROQ_MODEL` |
| Google Gemini | `GEMINI_API_KEY` and optionally `MM_GEMINI_MODEL` |
| Ollama | Install a local model and run Ollama with `OLLAMA_NO_CLOUD=1`. Set `MM_OLLAMA_MODEL` and optionally `MM_OLLAMA_URL` |
| Local OpenAI-compatible server | `MM_LOCAL_LLM_URL`, `MM_LOCAL_LLM_MODEL`, and optional `MM_LOCAL_LLM_API_KEY` |

Local URLs are loopback HTTP addresses, such as `http://127.0.0.1:8086`. Cloud requests require a separate confirmation for each operation. A report sends transcript windows. An assistant or study request sends retrieved excerpts and the question or focus topic. Keys remain server-side. This upgrade does not require any local-model installation to run the app.

The generative report shows both the number of transcript segments processed and the number actually cited. It lists ranges without validated notes and can be downloaded as TXT. Suggested transcript corrections are stored separately for audio review. To request MCQs, short or long questions, flashcards, exam revision notes, or concept explanations, use the lecture **Study Tools** tab. The original transcript and audio remain available.

[Provider behavior, coverage, and evaluation](docs/GENERATIVE.md)

```text
python -m pytest backend/tests
npm --prefix frontend test
npm --prefix frontend run build
python -m scripts.smoke_recording path/to/recording.wav --question "Who will finish the dashboard?"
```

Use the activated MeetingMind virtual environment or substitute its Python executable. The smoke script requires FFmpeg and genuine model assets, and expects a question with evidence in the chosen recording. [Evaluation methods and fixtures](docs/EVALUATION.md) describe how to measure model quality.

## Troubleshooting and limitations

- A missing FFmpeg error means both `ffmpeg` and `ffprobe` must be visible to the API process. Restart your terminal after changing PATH.
- If model loading fails, run the prefetch script to see the download error and check disk space. The Windows launcher writes backend logs under `storage/logs`. Retry the persisted job after fixing the problem.
- Choose CPU and Whisper Tiny on memory-constrained systems. Imported audio is limited to four hours and the configured byte limit.
- Summaries quote timestamped evidence. Detailed and complete views preserve coverage across the transcript, including its middle and end. Recognition and rule-based extraction can still miss statements or mishear names and code-switched words. Review the audio for flagged passages.
- The assistant uses structured evidence for supported intents and builds the semantic index on the first free-form search. The first semantic query can take longer while the encoder loads. Optional FLAN-T5 returns only a verified quotation. Speaker diarization is outside the current scope.
- Set `MM_PDF_FONT` to use a different TrueType font for Urdu glyph coverage. TXT and SRT preserve original Unicode for exact text handling.
- Deletion removes the meeting files and database rows through the application. Disk-level erasure and recovery from backups are outside the application's control.
- Startup applies additive SQLite migrations. The production image expects a persistent data volume.

See the [user guide](docs/USER_GUIDE.md), [architecture](docs/ARCHITECTURE.md), [API](docs/API.md), [AI pipeline](docs/AI_PIPELINE.md), [evaluation](docs/EVALUATION.md), and [viva preparation](docs/VIVA_PREPARATION.md).
