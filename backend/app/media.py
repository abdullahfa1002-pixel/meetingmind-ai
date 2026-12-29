import json
import logging
import os
import re
import shutil
import subprocess
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from .model_files import model_files
from .roman import URDU

SUPPORTED = {".mp3", ".wav", ".m4a", ".mp4", ".webm", ".ogg", ".flac", ".aac", ".mov", ".mkv"}


class MediaError(Exception):
    pass


class Cancelled(Exception):
    pass


def cpu_threads():
    return max(1, int(os.getenv("MM_CPU_THREADS", str(min(4, os.cpu_count() or 1)))))


def profile(settings, mode=None):
    return {
        "fast": ("tiny", 1),
        "balanced": (settings.whisper_model, 1),
        "high": ("medium" if settings.whisper_model == "medium" else "small", 3),
    }.get(mode, (settings.whisper_model, 1))


def run(tool, args, timeout):
    executable = shutil.which(tool)
    if not executable:
        raise MediaError("FFmpeg and ffprobe must be installed and available on PATH.")
    try:
        return subprocess.run([executable, *args], capture_output=True, check=True, timeout=timeout).stdout
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        raise MediaError("Could not decode an audio track from the recording.") from error


def prepare(source, target):
    # Exclude playlist and concatenation demuxers that can reference other files.
    permitted = "mov,mp3,wav,matroska,ogg,flac,aac"
    restrictions = ["-protocol_whitelist", "file,pipe", "-format_whitelist", permitted]
    probe = run("ffprobe", ["-v", "error", *restrictions, "-show_entries",
                             "format=duration:stream=codec_name,codec_type,sample_rate,channels",
                             "-of", "json", str(source)], 30)
    try:
        metadata = json.loads(probe)
        duration = float(metadata["format"]["duration"])
        stream = next((item for item in metadata.get("streams", []) if item["codec_type"] == "audio"), None)
    except (KeyError, ValueError, TypeError) as error:
        raise MediaError("The recording has no readable duration.") from error
    if not 0 < duration <= 4 * 3600:
        raise MediaError("Recording duration must be greater than zero and at most four hours.")
    if stream is None:
        raise MediaError("The recording has no audio track.")
    if source.suffix.lower() == ".wav" and (stream["codec_name"], stream["sample_rate"], stream["channels"]) == (
        "pcm_s16le", "16000", 1
    ):
        try:
            os.link(source, target)
        except OSError:
            shutil.copyfile(source, target)
        return duration
    run("ffmpeg", ["-nostdin", "-v", "error", "-y", *restrictions, "-i", str(source),
                   "-map", "0:a:0", "-t", "14400", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                   str(target)], 1800)
    return duration


@lru_cache(maxsize=1)
def whisper(model_name, device):
    from faster_whisper import WhisperModel

    required = ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]
    path = model_files(f"Systran/faster-whisper-{model_name}", required + ["preprocessor_config.json"], required)
    return WhisperModel(path, device=device, cpu_threads=cpu_threads(), num_workers=1,
                        compute_type="int8_float16" if device == "cuda" else "int8")


@lru_cache(maxsize=1)
def urdu_whisper(device):
    from faster_whisper import WhisperModel

    required = ["config.json", "model.bin", "vocabulary.json"]
    path = Path(model_files("Khubaib01/whisper-small-urdu-int8-ct2", required, required))
    tokenizer = path / "tokenizer.json"
    if not tokenizer.is_file():
        stock = Path(model_files("Systran/faster-whisper-small", ["tokenizer.json"], ["tokenizer.json"]))
        shutil.copyfile(stock / "tokenizer.json", tokenizer)
    return WhisperModel(str(path), device=device, cpu_threads=cpu_threads(), num_workers=1,
                        compute_type="int8_float16" if device == "cuda" else "int8")


def transcribe(path, language, settings, mode=None, timing=None, checkpoint=None):
    def infer(device):
        from time import perf_counter

        attempted = False
        tuned = None

        def tuned_model():
            nonlocal attempted, tuned
            if not attempted:
                attempted = True
                model_start = perf_counter()
                try:
                    tuned = urdu_whisper(device)
                except (ImportError, RuntimeError, OSError, ValueError):
                    logging.getLogger(__name__).warning("Urdu-tuned model unavailable. Using multilingual Whisper.", exc_info=True)
                finally:
                    if timing is not None:
                        timing["model_loading"] = round(timing.get("model_loading", 0) + perf_counter() - model_start, 3)
            return tuned

        if timing is not None:
            timing["model_loading"] = 0.0
        if mode == "high" and language == "ur" and (specialized := tuned_model()) is not None:
            return transcribe_with_model(path, language, specialized, beam, checkpoint)
        start = perf_counter()
        model = whisper(name, device)
        if timing is not None:
            timing["model_loading"] = round(timing["model_loading"] + perf_counter() - start, 3)
        return transcribe_with_model(path, language, model, beam, checkpoint, tuned_model if mode == "high" else None)

    name, beam = profile(settings, mode)
    if mode != "high":
        urdu_whisper.cache_clear()
    elif language == "ur":
        whisper.cache_clear()
    if settings.device == "cpu":
        return infer("cpu")
    import ctranslate2

    try:
        if ctranslate2.get_cuda_device_count():
            return infer("cuda")
    except (RuntimeError, OSError, ValueError):
        logging.getLogger(__name__).warning("CUDA unavailable. Retrying on CPU.", exc_info=True)
    return infer("cpu")


def transcribe_with_model(path, language, model, beam=1, checkpoint=None, tuned_model=None):
    if language in {"auto", "mixed"}:
        decoded = mixed_windows(path, model, beam, checkpoint, tuned_model, language)
    else:
        stream, _ = model.transcribe(
            str(path), language=language, task="transcribe", vad_filter=True,
            vad_parameters={"threshold": 0.38, "min_silence_duration_ms": 500, "speech_pad_ms": 400},
            beam_size=beam, best_of=beam, no_repeat_ngram_size=3,
        )
        decoded = ((segment, 0, float("inf"), language, False) for segment in stream)
    segments = []
    detected_languages = {}
    for segment, offset, maximum, detected, ambiguous in decoded:
        if checkpoint:
            checkpoint()
        if segment.text.strip():
            uncertain = ambiguous or segment.avg_logprob < -0.85 or segment.no_speech_prob > 0.4
            start, end = min(segment.start + offset, maximum), min(segment.end + offset, maximum)
            if end <= start:
                continue
            detected_languages[detected] = detected_languages.get(detected, 0) + (end - start)
            segments.append(dict(start=round(start, 3), end=round(end, 3),
                                 text=segment.text.strip(), uncertain=uncertain, source_language=detected))
    if not segments:
        raise MediaError("No intelligible speech was detected in the recording.")
    joined = " ".join(item["text"] for item in segments)
    has_urdu = bool(URDU.search(joined))
    has_english = bool(re.search(r"[A-Za-z]{2,}", joined))
    dominant = max(detected_languages, key=detected_languages.get)
    detected = language if language not in {"auto", "mixed"} else dominant
    if language in {"auto", "mixed"} and set(detected_languages) <= {"en", "ur"}:
        detected = "mixed" if has_urdu and has_english else "ur" if has_urdu else dominant
    return segments, detected


def bounded_segments(segments, duration):
    result = []
    for segment in segments:
        start, end = (min(duration, max(0, segment[key])) for key in ("start", "end"))
        if start < end:
            result.append({**segment, "start": start, "end": end})
    if not result:
        raise MediaError("No intelligible speech was found within the recording.")
    return result


def mixed_windows(path, model, beam, checkpoint, tuned_model=None, language_hint="auto"):
    import numpy as np
    from faster_whisper.audio import decode_audio
    from faster_whisper.tokenizer import Tokenizer
    from faster_whisper.transcribe import get_suppressed_tokens
    from faster_whisper.audio import pad_or_trim
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    rate = 16000
    audio = decode_audio(str(path), sampling_rate=rate)
    regions = get_speech_timestamps(audio, VadOptions(threshold=0.38, min_silence_duration_ms=440,
                                                     speech_pad_ms=220, max_speech_duration_s=24))
    if not regions:
        regions = get_speech_timestamps(audio, VadOptions(threshold=0.27, min_silence_duration_ms=350,
                                                         speech_pad_ms=250, max_speech_duration_s=24))
    # Obtain Faster-Whisper's pinned defaults without decoding any dummy speech.
    _, metadata = model.transcribe(np.zeros(rate // 10, dtype=np.float32), language="en", task="transcribe",
                                  beam_size=beam, best_of=beam, vad_filter=False,
                                  condition_on_previous_text=False, word_timestamps=False,
                                  temperature=(0.0, 0.2), no_repeat_ngram_size=3)
    base_options = metadata.transcription_options
    for region in regions:
        if checkpoint:
            checkpoint()
        window = audio[region["start"]:region["end"]]
        duration = len(window) / rate
        features = model.feature_extractor(window)
        encoded = model.encode(pad_or_trim(features[:, :-1]))
        # Language detection and same-model decoding share this encoder result.
        ranked = [(token[2:-2], probability) for token, probability in model.model.detect_language(encoded)[0]]
        detected, confidence = ranked[0]
        scores = dict(ranked)
        # Short Urdu regions can score as Hindi or Arabic. Test Urdu in ambiguous regional audio.
        urdu_score = scores.get("ur", 0) + scores.get("hi", 0) * 0.75 + scores.get("ar", 0) * 0.35
        english = scores.get("en", 0)
        upper_english, lower_arabic = (0.88, 0.12) if tuned_model else (0.76, 0.20)
        ambiguous_urdu = english < upper_english and scores.get("ar", 0) >= lower_arabic and duration <= 4.0
        regional = language_hint == "mixed" or detected in {"ur", "hi", "en"}
        primary = "ur" if regional and detected == "hi" and scores.get("ur", 0) >= 0.015 else detected
        candidates = [primary]
        if regional and primary != "ur" and (ambiguous_urdu or urdu_score >= 0.085 or (english < 0.86 and duration <= 4.0)):
            candidates.append("ur")
        if primary != "en" and english >= 0.2:
            candidates.append("en")
        options = []
        for candidate in candidates:
            selected = (tuned_model() or model) if candidate == "ur" and tuned_model else model
            tokenizer = Tokenizer(selected.hf_tokenizer, selected.model.is_multilingual, "transcribe", candidate)
            decode_options = replace(base_options, max_new_tokens=min(340, max(28, round(duration * 11))),
                                     suppress_tokens=get_suppressed_tokens(tokenizer, [-1]))
            if selected is model:
                stream = selected.generate_segments(features, tokenizer, decode_options, False, encoder_output=encoded)
            else:
                stream = selected.generate_segments(selected.feature_extractor(window), tokenizer, decode_options, False)
            result = [item for item in stream if item.text.strip() and item.no_speech_prob < 0.75]
            if result:
                score = sum(item.avg_logprob for item in result) / len(result)
                if ambiguous_urdu and candidate == "ur" and score >= -1.35 and any(
                    len(URDU.findall(item.text)) >= 4 and item.no_speech_prob < 0.5 for item in result
                ):
                    score += 0.9
                elif candidate == primary and not ambiguous_urdu:
                    score += 0.16
                options.append((score, candidate, result))
        if options:
            _, label, result = max(options, key=lambda item: item[0])
            for segment in result:
                yield segment, region["start"] / rate, region["end"] / rate, label, label != primary or confidence < 0.55
