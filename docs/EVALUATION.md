# Evaluation

[Evaluation fixtures](evaluation_samples.json) contain manually annotated English transcript segments with reference summaries, task owners and due dates, decision spans, and relevant passages for retrieval. They are authored examples for repeatable checks. They do not represent the range of university meeting conditions.

| Metric | Method |
| --- | --- |
| Word Error Rate | Transcribe a held-out recording with a verbatim reference. Normalize case and punctuation, then divide word-level edit distance by reference word count. Use the same policy across models and report how mixed-language words were tokenized. |
| ROUGE | Compare model output with each human summary using ROUGE-1 and ROUGE-L F1. Record model version and chunking settings alongside scores. |
| Action item precision, recall and F1 | Match detected tasks to annotated source spans one-to-one. Report precision as matched predictions divided by predictions and recall as matched annotations divided by annotations. Compute F1 as the harmonic mean. Inspect owner and date accuracy separately on matched tasks. |
| Retrieval | Compare the top passages to the annotated source segments. Report Recall@k and reciprocal rank, and separately check whether answers are supported verbatim by the cited text. Include questions with no supporting passage. |
| Processing time | Measure wall-clock time from upload to ready. Report hardware, recording duration, model and language, and whether model caches were warm. |

Run `python -m pytest backend/tests` for API, rules and FAISS checks. This suite mocks expensive models in its processing workflow and uses deterministic mock vectors to verify actual FAISS persistence. The frontend Vitest suite checks component behavior.

For genuine inference, run `python -m scripts.smoke_recording FILE --question QUESTION --reference "VERBATIM TRANSCRIPT"`. It processes a recording, checks transcription, summary, source retrieval and PDF output, and emits elapsed time and optional fixture WER. See [progress and verification](../PROGRESS.md) for execution results. Broader model quality requires a held-out set with English, Urdu, code-switching and different recording conditions.

Run `python -m scripts.evaluate` to score extraction and the quick summary on the annotated fixtures. Add `--models` to compute Recall@5 and mean reciprocal rank with real multilingual embeddings. The evaluator matches tasks by annotated source segment and supplies the annotated participant list to mirror the upload workflow.

`python -m scripts.benchmark_upgrade RECORDING --language auto --mode balanced --repeat 2` measures upload-to-ready and PDF with cold and warm in-process model instances. Its two runs use separate databases so warm tests still transcribe the recording. Optional `--question` measures the first free-form semantic query independently. Use `--mode fast` or `--mode high` to compare Whisper profiles.

Real audio spot checks used the [public English Whisper speech fixture](https://github.com/openai/whisper/blob/main/tests/jfk.flac) and the [Loudness.ai Urdu Sukhan public clips](https://huggingface.co/datasets/Loudness-ai/urdu-sukhan-asr-examples). The joined Urdu and English clip combines Common Voice Urdu (CC0) and FLEURS English (CC BY 4.0). The phone-line sample is Common Voice Urdu with the publisher's filtering. IndicVoices and UrduSpeech examples are attributed to AI4Bharat under CC BY 4.0 by the dataset card. Audio remains in ignored local directories. For meeting coverage, the automated long transcript fixture includes tasks near the end, a middle blocker and an edited paragraph larger than one chunk.

The Pakistani English test used the [Urdu1 speaker recording and elicitation paragraph](https://accent.gmu.edu/samples/urdu1/) from George Mason University's Speech Accent Archive under CC BY-NC-SA 4.0. The benchmark compares case-folded orthographic words, ignoring punctuation. Pass the reference text with `--reference-file`. The single participant's read speech does not establish broader accent accuracy.

Run `python -m scripts.quality_benchmark --meeting ID` to inspect report coverage, categories, keyword changes and analysis timings from a read-only SQLite connection. For CPU comparison, set `MM_CPU_THREADS` to 4, 6, or 8 before starting a fresh process with `python -m scripts.quality_benchmark --audio PREPARED.wav --model base` or `--model small`. Add `--index` to `scripts.benchmark_upgrade` to measure search indexing after report readiness. Report working-set peaks separately from system memory samples.
