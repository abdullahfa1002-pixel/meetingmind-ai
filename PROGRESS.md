# MeetingMind AI progress

## CPU and report quality follow-up

The matching 39:52 recording's original job spent **1,055.25 s in speech recognition** out of the reported 17:47. CPU time was dominated by separate encoder passes for language detection, primary decoding, and fallback hypotheses. Auto mode now shares an encoder result when hypotheses use the same model. The default is four CPU threads for Base, one worker, INT8, VAD, beam size 1 and no word-level timestamps. Small and the Urdu-tuned model remain available.

The executive summary had been formed by joining selected transcript sentences. Ranking rewarded question fragments, and the English tokenizer's stopwords missed Roman Urdu. The new **structured extractive report** groups timestamped technical topics and evidence by content type, with lecture-specific definitions, explanations, examples and revision notes. The actual saved transcript produced 17 report windows, covered all 534 segments, and yielded 2 definitions, 7 explanations, 1 example and 8 cited takeaways. It generated no lecture tasks or decisions. The old top keywords were `aik`, `mein`, `par`, `aap`, `aur` and `bhi`. New leading phrases include `proactive approach`, `administrative security`, `regulatory framework`, `user registration` and `security policy`.

### CPU thread comparison

Fresh processes used cached weights and the same 60-second excerpt from the 39:52 recording. The transcription column includes model initialization. Results are single runs on a loaded Windows host. Peak process working set is the Windows process high-water mark and is separate from system RAM utilization.

| Model | Threads | Transcription | Speech recognition | Peak process RAM |
| --- | ---: | ---: | ---: | ---: |
| Base, previous implementation | 4 | 23.35 s | 21.76 s | Unrecorded |
| Base | 4 | 15.48 s | 13.82 s | 347.5 MiB |
| Base | 6 | 18.04 s | 16.42 s | 348.0 MiB |
| Base | 8 | 16.06 s | 14.75 s | 347.5 MiB |
| Small | 4 | 33.48 s | 31.53 s | 724.3 MiB |
| Small | 6 | 33.01 s | 31.04 s | 724.3 MiB |
| Small | 8 | 43.30 s | 40.98 s | 724.5 MiB |

Base with four threads took 33.7% less transcription time on this excerpt. On the separate 13.84-second public Urdu–English clip, Base detected both scripts in 4.80 s and Small selected English only in 10.52 s. The 60-second excerpt had no independent reference transcript. Word counts and script retention do not establish WER or overall accuracy. The entire original recording was not retranscribed, so a new 40-minute runtime and an old-versus-new process peak for that full recording are unavailable. The user's original 87% Task Manager reading measures total system RAM.

### Separate end-to-end run

A 69.20-second public mixed-audio fixture reached PDF in 22.33 s. Audio preparation took 0.127 s, Whisper initialization 2.739 s, recognition 18.991 s, Roman Urdu conversion 0.030 s, keyword extraction 0.002 s, summarization 0.009 s, database read 0.005 s, transcript write 0.010 s and report write 0.014 s. The report used 382.2 MiB peak process RAM before indexing. System RAM sampled 92.9% at its highest reporting checkpoint. Opening semantic search later took 21.907 s overall, including 21.213 s for the cold encoder, 0.625 s for embeddings and 0.010 s for index writes. It did not delay the report.

All 17 backend tests and 3 frontend tests passed. The TypeScript and Vite production build passed. The updated running app regenerated the actual 39:52 report in 0.48 s of recorded stage time, without transcription. A hash of the original text and timestamps matched before and after for all 534 segments. All four saved meetings were retained, and the revision endpoint returned 12 source-linked cards. Headless Edge verified the live lecture overview, timings, detailed notes, revision cards, transcript and mobile width. Reproducible commands are in [the README](README.md) and [evaluation guide](docs/EVALUATION.md).

## Performance and multilingual upgrade

- Auto mode now localizes language decisions to voiced windows. Urdu, English, and uncertain code-switching results keep their timestamps. You can switch between the original text and Roman Urdu. The on-device English presentation uses QuickMT with a review label when it drops checked source details.
- The report pipeline replaces the English DistilBART pass and the non-English five-excerpt limit with overlapping, source-linked windows. The quick overview, topic-wise detailed summary and complete minutes share evidence. The complete report records coverage and can include the transcript.
- FFmpeg audio and the original transcript are checkpointed. File hashes bypass redundant transcription when another saved meeting has the same bytes and configuration. The worker reuses models and defers the multilingual MiniLM and FAISS index until a free-form assistant query needs it.
- The frontend adds processing profiles, output controls, stage and time displays, cancellation, resume, transcript toggles, three report views, and PDF transcript inclusion within the existing layout.
- Startup adds SQLite columns in place. Upgrading the live database preserved all three existing meetings. Older reports remain available. Regenerating an existing transcript creates the upgraded views.

## What caused the original symptoms

The older Auto setting detected a dominant language and only enabled Whisper's multilingual mode for the separate Mixed setting. Even that mode could label a long decoder window with one language. An English-first result could therefore hide a short Urdu turn. For performance, the old worker initialized DistilBART and generated a summary on the English path, then loaded the embedding model and built the FAISS index before declaring any report ready. Summary coverage differed by language. DistilBART compressed English in repeated generation passes, while other languages eventually received only the five highest-scoring excerpts.

## Measured checks

Times are wall-clock seconds on the workspace Windows AMD host with CPU inference. Cold means a fresh application process with weights already on disk. Warm means a second job using the same model instances, in a fresh temporary database to avoid transcription-cache hits. These smoke fixtures do not estimate population accuracy.

| Fixture and profile | Before | After | Observation |
| --- | ---: | ---: | --- |
| 15.58 s JFK speech wrapped in MP4, Whisper Base, explicit English | 35.33 s cold through PDF | 16.57 s cold, 2.22 s warm through PDF | The transcript matched all 22 reference words after normalization. |
| 13.84 s public joined Urdu–English clip, Balanced | — | 15.21 s cold through PDF | Urdu and English regions were retained. The Urdu fragment was inaccurate and marked for audio review. |
| Same joined clip, Fast and High Accuracy | — | 9.53 s and 26.23 s cold through PDF | Both profiles misrecognized the brief Urdu turn on this clip, including the tuned High Accuracy rerun. |
| 3.64 s public phone-line Urdu clip, explicit Urdu | — | 8.45 s Balanced and 10.21 s tuned High Accuracy through PDF | High Accuracy recovered the final words and produced readable Roman Urdu. |
| 69.20 s concatenation of the same joined clip, Fast | — | 20.68 s cold through PDF | All 15 recognized segments were analyzed. Tiny repeatedly misrecognized the Urdu turn. |
| 48.38 s Pakistani English sample, Balanced and explicit English | — | 12.30 s cold through PDF | Five word errors in 69 reference words (7.25% WER) on the archive's Urdu1 speaker. |

No warm baseline was measured for the previous application. The first free-form assistant request on the English fixture took 37.28 s with a fresh encoder under concurrent checks, and a warm model took 0.10 s for the same query on a new temporary index. Structured questions do not pay that cost. PDF rendering in those short upgraded runs took 0.01–0.02 s. The same-passage Urdu and English samples are used for smoke testing, not broad WER claims.

The two annotated English transcripts still matched all four task spans, owners and deadlines. The upgraded evaluation run returned ROUGE-L F1 of 0.408 and Recall@5 of 0.75 across four questions. A separate long transcript test checks a middle blocker and end-of-meeting task, plus a single edited segment longer than one token window. See [evaluation commands and fixture attribution](docs/EVALUATION.md).

## Verified and remaining

- All 15 backend unit and API tests passed, including retry, cache reuse, migration, multilingual examples, and multi-page original-script PDF. All 3 frontend component tests and the production build passed. Edge verified upload controls, legacy report access, summary tabs, transcript toggling, and mobile width.
- Unverified conditions include sustained live overlapping speakers, broad Pakistani English accent coverage, CUDA throughput, and accuracy across a held-out set of naturally code-switched meetings. The benchmark host reported zero CUDA devices. Whisper can still mishear names or language switches within a short utterance. The application flags low-confidence text and links back to the audio.
- The separate mushroom analysis remains under `data/`.

## Generative intelligence

The saved proxy lecture is 40:03 long and contains 455 transcript segments. Its existing recording job still shows 7:51 after all generation checks. The original transcript response matched byte for byte, generation calls reused the cached job, and the existing audio remained available.

The first local benchmark used Qwen2.5 0.5B on CPU. In 1:34 it processed all 15 windows, cited two segments, and produced no validated overview. A second run with Qwen2.5 1.5B took 6:38. It produced five topic notes and three overview paragraphs, with ten segments cited across the beginning, middle and end. Eleven windows produced no validated notes. Manual review found a claim about bypassing authentication that the assistant's cited line did not support. The implementation now uses stricter citation and claim checks. Treat the benchmark reports as partial.

The 1.5B run exercised the real multilingual vector index and keyword retrieval, generated three flashcards and one four-choice question, and verified timestamps against the saved transcript. The model answered a Roman Urdu request in English. The current language validator rejected that behavior in a direct follow-up request. Natural Roman Urdu and complete lecture coverage remain open acceptance items for a better model.

The stricter report run took 3:49 on the same 1.5B model. All 15 windows were processed. Two notes and one overview paragraph passed validation, with four cited segments in two time ranges and 13 uncovered windows. None of the nine source concepts in the topic audit matched a note in its corresponding time range. Narrowing the context yielded two validated flashcards. The assistant response was still fragmentary, and later validation rejects trailing unfinished clauses. The offline lecture export returned HTTP 200 and the original transcript still matched byte for byte.

All 27 backend tests, all three frontend tests, and the production build passed. Edge verified the live report, language choices, source coverage, export control, study tools, and assistant. OpenAI, Groq, Gemini and Ollama adapters were exercised with mocked HTTP responses. The lecture was used with a loopback model and no cloud credentials. [Generative setup and evaluation](docs/GENERATIVE.md)

## Generative repair on the saved lectures

The inspected recordings were the 40:03 proxy lecture (455 segments, existing job 471.13 s) and the 39:53 network-scanning lecture (510 segments, existing job 495.16 s). The repair tests used the stored transcripts. They compared source IDs, original text, and timestamps against the saved transcript and checked that recording-job start times stayed unchanged.

The original Qwen2.5 1.5B raw responses were checked locally. Five sampled completions ended normally. Inputs were 219–732 provider-reported tokens. The assistant returned a useful proxy paraphrase with an empty source list. Several MCQs supplied an answer absent from their own options. One note used a type label as its title, and another attached an unsupported claim to unrelated IDs. The old assistant, study, and note samples returned zero usable items. These samples did not fail because of a model timeout or an output-length stop.

The repair passes stable saved segment IDs, corroborates omitted or weak citations against retrieved passages, keeps validated items from mixed batches, and exposes reason codes without logging private text by default. It widens definition and comparison searches to explanatory neighbors, labels quotations and transcript exercises separately, and adds result stages, per-run timing, sampled memory, and verified partial results. Successful and partial outputs are cached by source revision and request settings.

| Real CPU test | Elapsed | Outcome |
| --- | ---: | --- |
| Qwen2.5 1.5B, mixed-language proxy question | 48.74 s | Supported setup and forwarding explanation after citation repair. Partial state because additional text failed evidence checks. |
| Qwen2.5 1.5B, network definition in Roman Urdu | 11.07 s | Excerpts returned. Both attempts failed the language check. |
| Qwen2.5 1.5B, 3 network MCQs | 62.43 s | One generated MCQ and two labeled transcript exercises. |
| Qwen2.5 3B Q4_K_M, mixed-language proxy question | 16.05 s | A complete supported answer with resolved citations. |
| Qwen2.5 3B Q4_K_M, 10 network MCQs before seeded answer repair | 186.51 s | Ten labeled transcript exercises. The model's cards were rejected, including ten invalid option sets or answer keys. |
| Qwen2.5 3B Q4_K_M, 5 proxy short questions and 5 flashcards | 120.37 s and 112.41 s | Five short transcript exercises. Two generated flashcards and three transcript exercises. |
| Qwen2.5 3B Q4_K_M, deliberately unrelated question | 0.08 s, or 7.46 s with general knowledge | No transcript answer or citations. The opted-in request provided general knowledge separately. |
| Llama 3.2 3B Q4_K_M, mixed-language proxy question | 16.39 s | Supported answer resolved to the original transcript. |
| Llama 3.2 3B Q4_K_M, network definition in Roman Urdu | 31.74 s | Readable Roman Urdu response with English technical terms. The emitted wording included a Hindi term. A later locale rule converts that term to familiar Pakistani usage. Three cited lines supported the explanation. |
| Llama 3.2 3B Q4_K_M, 3 network MCQs after the seeded answer prompt | 110.51 s | One generated MCQ and two labeled transcript exercises. |

The Qwen 3B comparison used a 2560-token context, four CPU threads, and quantized KV caches. The runner reached 2,457 MiB in the Windows process peak working set. At the busiest sampled point during the first Roman Urdu run, the host had 214 MiB of available memory and deferred loading the embedding encoder. The broader 3B model is optional. [Qwen GGUF](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/tree/main)

Llama used the same runner settings with only one model loaded. Its sampled runner working set reached 2,670 MiB, and host available memory briefly fell to 134 MiB during the MCQ run. Qwen2.5 1.5B is the lower-memory fallback. The single-window 3B report trials were cancelled after one Qwen window and two Llama windows. Those timings prompted the compact local report mapping path. [Llama GGUF](https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/tree/main)

The compact Llama report finished in 242.94 s. It reviewed all 15 windows of the 510-segment network lecture and returned one validated generated note citing two segments. Fourteen windows remained without a cited note and the generated overview failed validation. The report retains the extractive topic index and explicitly shows partial coverage. Its sampled runner working set reached 2,146 MiB and available system memory fell to 294 MiB. Model calls accounted for 242.20 s of the elapsed time. Complete generative lecture notes are an open quality item for the tested CPU models.

On the same network lecture, Llama returned an English definition in 17.04 s and the supported Roman Urdu definition above in 31.74 s. The tested Roman Urdu follow-up returned related transcript excerpts in 36.12 s because the attempted answer failed the checks. The normalized-English definition also showed why citations benefit from aligning across several contiguous ASR lines, even when the model has the overall idea right.

All 34 backend tests and four frontend tests passed, and the production frontend built successfully. Headless Edge verified model discovery, provider persistence across tabs, partial quiz and source rendering, and the report on mobile width. The final runner was configured to sleep after 45 seconds and its measured idle working set was 10 MiB. Cloud-provider behavior was tested with mocked HTTP responses. No lecture content was sent to a cloud provider in these tests.

## Deployment preparation

The release adds a private single-owner production workspace, persistent Docker layout, HTTPS reverse proxy, a Vercel build, and GitHub CI. Private storage, model caches, notebooks from the separate dataset project, browser profiles, and local credentials are ignored. The staged release has a path, size, and credential-pattern check.

The local model endpoint answered a real model-discovery request and completed a synthetic JSON prompt. Ollama did not answer on its default loopback port. OpenAI, Groq, and Gemini had no configured credentials, so no live inference call was made to them. The frontend production dependency audit reported zero advisories after updating Axios and React Router. The tested production HTTP dependency set includes the updated FastAPI, Starlette, and multipart parser.

An isolated HTTPS smoke run on Windows passed unauthorized-access checks and processed public English and Urdu-English samples. It verified the summary, Roman output, revision route, PDF, audio ranges, and meeting history after restart. The original local workspace and its recordings stayed in place. The Docker image and a deployed 40-minute recording test still need a suitable host.

The free Windows preview used localhost.run after two Cloudflare Quick Tunnel provisioning timeouts. Its SSH identity matched the provider's published ED25519 fingerprint. Over public HTTPS, the preview passed sign-in, unauthorized-recording and upload checks, and local model discovery. A public 15.58-second recording completed and its saved summary and PDF were verified over the tunnel. The upload response timed out at the client while the free tunnel was throttling. The backend accepted and completed that request. The preview uses a separate database and cloud generation is disabled. No private recordings were copied to it.

The authorized Vercel Hobby project is configured for the `frontend` root, Vite and Node 22. The preview runs the UI and API on its own HTTPS origin. The Vercel project and the GitHub CI workflow are prepared for an eventual stable deployment.

The complete patched Python dependency set passed `pip check` and 37 backend tests in an isolated environment. The HTTPS smoke test also passed on that environment. Four frontend tests and the production build passed. Directly against the preview backend, a 2,390.86-second sparse public-speech fixture was queued in 0.03 seconds and finished in 9.11 seconds, with speech timestamps verified near both ends. This test establishes duration and timestamp handling for sparse audio. The public tunnel and continuous speech at this duration were outside that measurement.
