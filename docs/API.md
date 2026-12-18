# API reference

The base path is `/api/v1`. Interactive schemas are at [Swagger UI](http://127.0.0.1:8000/docs). A failed request returns a `detail` value with a message or validation errors.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health`, `/dashboard` | Health and stored statistics |
| GET | `/meetings` | Search, filter, and paginate |
| POST | `/meetings` | Upload multipart recording and queue processing |
| GET, PATCH, DELETE | `/meetings/{id}` | Read, rename, or delete a meeting |
| GET | `/meetings/{id}/status` | Poll persisted job state |
| POST | `/meetings/{id}/retry` | Queue a failed job again |
| POST | `/meetings/{id}/cancel` | Request safe cancellation at the next checkpoint |
| PATCH | `/meetings/{id}` | Set the content type and queue analysis of the saved transcript |
| GET | `/meetings/{id}/revision` | Create grounded lecture revision questions and available cloze MCQs |
| POST | `/meetings/{id}/prepare-search` | Prepare semantic embeddings when the assistant opens |
| GET | `/meetings/{id}/audio` | Stream processed WAV with range support |
| GET | `/meetings/{id}/transcript` | Read ordered transcript segments |
| PATCH | `/meetings/{id}/transcript/{segment_id}` | Update segment text |
| POST | `/meetings/{id}/regenerate` | Analyze the saved transcript |
| GET | `/meetings/{id}/decisions`, `/meetings/{id}/keywords` | Read extracted insights |
| GET | `/tasks` | Search or filter tasks across meetings |
| POST | `/meetings/{id}/tasks` | Create an action item |
| PUT, PATCH, DELETE | `/tasks/{task_id}` | Edit task, change status, or delete |
| GET, POST | `/meetings/{id}/chat` | Read history or ask a query with `{"question":"…"}` |
| GET | `/generation/providers` | List provider availability and default models |
| GET | `/generation/providers/{provider}/models` | Test the connection and discover models using provider metadata |
| GET, POST | `/meetings/{id}/generations` | List previous runs by purpose or queue generation from a saved transcript |
| GET | `/meetings/{id}/generations/{run_id}` | Read progress, elapsed time, and the completed result |
| POST | `/meetings/{id}/generations/{run_id}/cancel` | Request cancellation of one generation |
| POST | `/meetings/{id}/generations/{run_id}/retry` | Resume a current run using its saved settings and retained items |
| GET | `/meetings/{id}/generations/{run_id}/download` | Download completed generative notes as TXT |
| GET | `/meetings/{id}/generations/{run_id}/study.csv` | Export study questions, options, answers, and sources |
| GET | `/meetings/{id}/export/{format}` | Download `pdf`, `txt`, `srt`, `csv`, or `minutes` |
| GET, PUT | `/settings` | Read or change model configuration |
| POST, DELETE | `/demo` | Seed or reset the sample meeting |

Upload fields are `file`, `title`, `meeting_date` (ISO date), optional comma-separated `participants`, and `language` (`auto`, `en`, `ur`, or `mixed`). A successful upload returns HTTP 202 and a meeting `id`. Poll status until `ready` or `failed`. Corrupt media yields an asynchronous failure once ffprobe validates the recording. Invalid size, extensions, or metadata yield immediate 4xx responses.

Upload accepts `processing_mode` (`fast`, `balanced`, `high`) and `output_language` (`mixed`, `roman`, `en`, `original`). The language option is also accepted by details, transcript, decisions, exports and chat. The PDF and minutes exports accept `include_transcript=true`. A job exposes `elapsed`, `started_at`, `timings` and `cancel_requested`. The transcript becomes available as soon as the transcription checkpoint commits. Failed and cancelled jobs can be resumed. Action item writes accept `start_date` independently of `deadline`.

Upload and PATCH accept `content_type` values `auto`, `meeting`, `lecture`, and `conversation`. The resolved type is in `summary.structured.content_type`. Changing the override regenerates analysis from the stored transcript. No audio upload or ASR run is needed.

Meeting filters are `q`, `status`, `start`, `end`, `sort`, `offset`, and `limit`. Task filters are `q`, `status`, `overdue`, and `sort`. Task write fields include `title`, `description`, `assignee`, `deadline`, `priority`, and `status`. Setting an unknown owner or date to JSON null preserves it as missing.

Generation accepts `purpose` (`report`, `assistant`, or `study`), `provider`, optional `model`, and `language` (`mixed`, `roman`, or `en`). Assistant requests supply a `prompt` and can set `general_knowledge` or link a same-transcript follow-up with `previous_id`. Lecture study requests accept `study_kind`, `count` (1–20), `difficulty` (`easy`, `medium`, or `hard`), and an optional focus prompt. Reports can request separate suggestions with `corrections`. Cloud submissions and retries require `allow_external: true`. A successful submission returns HTTP 202 and a generation ID. Repeating the same configuration can return that ID from the cache. The detail endpoint can return partial results, pipeline stage, and content-free diagnostics.
