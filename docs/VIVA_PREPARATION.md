# Viva preparation

**Why use a background worker?** Transcription and model inference can outlive an HTTP connection. Upload returns HTTP 202 while a persisted job records progress and can be retried.

**How are the timestamps obtained?** Faster-Whisper supplies each segment's start and end time relative to the converted audio. FFmpeg preserves the audio timeline used for playback. The UI seeks to the selected segment.

**How are long recordings summarized?** The transcript is split into overlapping lexical token windows. Every window contributes to a shared set of source-linked evidence. The application selects representative excerpts for the quick overview, groups detailed excerpts by topic and retains the full set of distinct utterances in complete minutes.

**How does semantic search differ from keyword search?** Transcript search finds literal text. Semantic search compares multilingual dense vectors, so an answer may rank for a paraphrased question that shares few words with the passage.

**Why is inner product equivalent to cosine similarity here?** Embeddings are normalized to unit length, so their Euclidean norms multiply to one in the cosine similarity formula.

**How do you avoid invented deadlines?** Date normalization runs only on explicit deadline expressions with a calendar reference. The original wording stays attached to the task as well as the evidence timestamp.

**Why can assistant answers still be incomplete?** Retrieval can miss relevant passages and a related excerpt may only partly answer the question. The UI shows evidence for review, and the optional generating model must produce a verbatim excerpt to display it.

**How do you evaluate transcription?** Align reference and predicted words, then divide the total insertions, deletions and substitutions by the number of reference words.

**What changes for a public deployment?** Add user authentication, per-meeting authorization, process isolation for media work, resource limits, and a shared job queue for multiple worker processes.
