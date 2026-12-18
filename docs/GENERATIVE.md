# Generative intelligence

Select a provider and model in Generative Notes, Study Tools, or AI Assistant. The browser remembers these two choices across tabs and reloads. Test connection and list models checks the provider's model endpoint using the backend configuration. The request sends no transcript. External generation still requires consent for each submission or retry.

## Study and assistant workflow

Study Tools accepts 1 to 20 items, a difficulty, a focus topic, and a writing language. Activities include MCQs, short and long questions, flashcards, true/false, exam revision notes, concept explanations, and interactive quizzes. The quiz records selections, shows explanations and timestamped sources, and supports restarting or revealing answers. Copy uses the current cards and CSV includes answers, explanations, and timestamps.

Generation keeps validated items from mixed-quality batches. A partial run reports how many items it returned and can retry missing items with its saved settings. Some short questions and flashcards can use a clearly labeled transcript exercise. For those exercises the missing term is taken from the cited line. Review whether the transcript itself is correct, especially for uncertain or code-switched audio.

The assistant accepts a follow-up linked to the previous question from the same transcript revision. It routes whole-lecture requests through a distributed topic index and ranks focused requests using ranked terms and neighboring passages. An optional separately labeled general explanation uses the question alone. When an answer cannot be verified, the assistant shows a limitation and, where available, related transcript excerpts.

The existing audio worker prioritizes queued recordings. Generative requests reuse the saved transcript and run in the background. Each completed report window is saved, so a retry with the same configuration resumes at the next unfinished window. A transcript edit or content-type change invalidates old results for that view.

The report analyzes bounded token-estimated windows, asks for cohesive typed paragraphs, and deduplicates overlapping topic notes. The overview receives validated notes from different parts of the recording. When synthesis is incomplete, the transcript topic index and uncovered windows remain available. The report counts processed and cited segments separately. It checks for recurring concepts in the beginning, middle, and end.

For longer local runs without transcript-correction suggestions, the CPU path analyzes each window for topics and groups representative surrounding passages from three adjacent windows into one inference request. Coverage still reports the original windows. Windows that produced no cited note remain flagged for review. Correction requests retain the full individual-window path.

Generation passes stable saved segment IDs with each excerpt. The backend resolves timestamps using the same transcript revision and rejects unknown citations. It can independently align a missing citation with retrieved contiguous text, subject to checks for terms, numbers, polarity, and acronyms. Common paraphrases and Roman Urdu variants share normalized terms. These checks are conservative heuristics. Use the linked audio to verify claims and terminology.

English, Roman Urdu and mixed-language choices change the provider instructions. The Roman Urdu mode checks for Urdu wording before displaying a provider's prose. The check detects some language failures and fluency still depends on the selected model. Technical corrections are optional segment-level suggestions. They retain the original phrase, a separate proposed segment, and the timestamp for audio review.

The generative assistant uses BM25-style keyword scoring and fuses the ranking with multilingual vector candidates when a current index and memory for the encoder are available. It expands adjacent segments and budgets context before sending prompts. Keyword extraction remains available when memory is tight.

## Provider failure and privacy

Cloud adapters use fixed provider endpoints and reject requests without explicit confirmation. Local providers accept loopback URLs. Use a trusted local inference server and run Ollama with `OLLAMA_NO_CLOUD=1`. MeetingMind checks Ollama model metadata before sending any excerpts and rejects cloud tags and remote aliases. The backend uses bounded request timeouts and retries temporary failures and short rate limits. The generation UI labels failures and leaves offline results available. [Ollama local-only setup](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

Provider references are [Groq Chat Completions](https://console.groq.com/docs/api-reference), [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai), [OpenAI JSON mode](https://developers.openai.com/api/docs/guides/structured-outputs), and [Ollama Chat API](https://docs.ollama.com/api/chat).

## Local diagnostics and CPU testing

Open Generation diagnostics on a completed run for elapsed time by stage, reason counts, and sampled memory. API results include recent reason codes and provider-reported prompt tokens, completion tokens, and finish reasons when the provider supplies them. A local runtime PID can be set with `MM_LOCAL_RUNNER_PID` for sampled runner memory. The local compatible stream can close between events when cancelled. Other requests stop at the next checkpoint or configured timeout. Set `MM_LOCAL_STREAM=0` for a compatible runtime that does not support streaming.

Default diagnostics omit transcript text, prompts, responses, and credentials. For local investigations only, `MM_GENERATION_PRIVATE_DEBUG=1` writes prompt and response text to `storage/logs/generation-<id>.private.jsonl`. Treat these files as private and remove them when the investigation is complete. This switch applies to local providers. It records no request headers or API keys. Keep it off during routine use. Set `MM_LOCAL_JSON_SCHEMA=0` if an older compatible server only supports JSON-object mode.

On the Ryzen 5 Windows host, use one runner model at a time. With llama.cpp, a 2560-token context, four threads, and a quantized KV cache were used for the 3B tests. The workstation launcher can use `--sleep-idle-seconds 45` to release model memory between requests. Select the exact alias reported by the connection test. Qwen2.5 1.5B remains the low-memory option. Model availability, actual timings, and limitations are recorded in [PROGRESS.md](../PROGRESS.md). [llama.cpp idle sleep](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md#sleeping-on-idle)
