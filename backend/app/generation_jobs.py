import hashlib
import json
import logging
import os
from dataclasses import replace
from time import perf_counter

from sqlalchemy import select
import psutil

from . import generative, generation_trace
from .db import Generation, Job, Meeting
from .providers import ProviderError, configure, discover

LOGGER = logging.getLogger(__name__)


def fingerprint(segments):
    payload = [(item["id"], item["start"], item["end"], item["text"], item.get("uncertain")) for item in segments]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()


def cache_key(revision, config):
    payload = [generative.VERSION, revision, config]
    if config["purpose"] != "report":
        payload.append(generative.AUXILIARY_VERSION)
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def public(run, include_result=False):
    result = run.result if include_result else None
    status, stage, error = run.status, run.stage, run.error
    if include_result and status == "ready" and result:
        purpose = run.config["purpose"]
        if purpose == "study" and not result.get("cards"):
            status, stage, error = "failed", "Failed", "This run produced no validated study items."
        elif purpose == "assistant" and not (result.get("sources") or result.get("general_knowledge")):
            status, stage, error = "failed", "Failed", "This run produced no verified answer."
        elif purpose == "report" and result.get("coverage", {}).get("uncited_windows"):
            status, stage = "partial", "Partial results available"
    if include_result and run.status in {"queued", "running", "cancelled"} and run.partial:
        if run.config["purpose"] == "study":
            result = {"cards": run.partial, "requested": run.config.get("count", 3)}
        if run.config["purpose"] == "report":
            result = {"topics": generative.merge([note for chunk in run.partial for note in chunk["notes"]])}
    return {
        "id": run.id, "status": status, "provider": run.config["provider"], "model": run.config["model"],
        "purpose": run.config["purpose"], "language": run.config["language"], "study_kind": run.config["study_kind"],
        "prompt": run.config["prompt"], "error": error, "processed": run.processed, "total": run.total,
        "current_validation": run.cache_key == cache_key(run.revision, run.config),
        "elapsed": run.elapsed, "result": result, "stage": stage,
        "diagnostics": run.diagnostics if include_result else None,
    }


def perform(worker, identifier):
    from .worker import transcript

    started = perf_counter()
    with worker.sessions() as session:
        run = session.get(Generation, identifier)
        if run is None:
            return
        meeting = session.get(Meeting, run.meeting_id)
        if meeting is None:
            return
        segments = transcript(session, meeting.id)
        prior = session.get(Generation, run.config.get("previous_id")) if run.config.get("previous_id") else None
        earlier = (prior.config["prompt"] if prior and prior.meeting_id == meeting.id and
                   prior.revision == run.revision and prior.config["purpose"] == "assistant" else "")

    def check():
        with worker.sessions() as session:
            current = session.get(Generation, identifier)
            if not current or current.status != "running" or worker.stop.is_set():
                raise InterruptedError

    def update(stage):
        with worker.sessions.begin() as session:
            current = session.get(Generation, identifier)
            if not current or current.status != "running" or worker.stop.is_set():
                raise InterruptedError
            current.stage = stage
            current.elapsed = round(run.elapsed + perf_counter() - started, 2)

    trace = generation_trace.Trace(worker.storage, identifier, update, check)
    token = generation_trace.active.set(trace)
    try:
        if fingerprint(segments) != run.revision:
            raise ProviderError("The transcript changed. Generate a new report from the current text.")
        config = run.config
        provider = configure(config["provider"], config["model"], consent=run.consent)
        detail = {"concise": "Use concise wording.", "detailed": "Include detail supported by the cited material."}
        complexity = {"plain": "Explain in plain language.", "technical": "Use precise technical language suited to the source."}
        style = " ".join(filter(None, (detail.get(config.get("detail")), complexity.get(config.get("complexity")))))
        if style:
            provider = replace(provider, style=f"\nWriting preferences: {style}")
        if provider.name == "local":
            with generation_trace.timed("provider_check", stage="Checking provider connection"):
                models = discover(provider.name)["models"]
                if models and provider.model not in models:
                    raise ProviderError(f"The local server is running, but {provider.model} is not loaded. "
                                        "Choose a model from the connection test.")
        runner_pid = os.getenv("MM_LOCAL_RUNNER_PID", "")
        if not provider.cloud and runner_pid.isdigit():
            try:
                trace.runner = psutil.Process(int(runner_pid))
            except psutil.Error:
                pass
        with generation_trace.timed("transcript", stage="Loading saved transcript"):
            evidence = generative.as_evidence(segments, meeting.participants)
            generation_trace.request_metadata(transcript_segments=len(evidence))

        def checkpoint(processed, total, partial):
            paused = False
            with worker.sessions.begin() as session:
                current = session.get(Generation, identifier)
                if current is None or current.status != "running" or worker.stop.is_set():
                    raise InterruptedError
                current.processed, current.total, current.partial = processed, total, list(partial)
                current.elapsed = round(run.elapsed + perf_counter() - started, 2)
                if session.scalar(
                    select(Job.meeting_id).filter_by(status="queued").limit(1)
                ):
                    current.status = "queued"
                    current.stage = "Paused for recording processing"
                    paused = True
            if paused:
                raise InterruptedError

        purpose, language = config["purpose"], config["language"]
        if purpose == "report":
            result = generative.report(provider, evidence, language, config["content_type"],
                                       config["corrections"], list(run.partial), checkpoint, focus=config.get("prompt", ""))
            usable = bool(result["topics"])
            partial = bool(result["coverage"]["uncited_windows"] or result["overview_origin"] != "generated")
        else:
            topic = config["prompt"]
            query = topic
            if earlier and generative.intent(topic) != "whole":
                query = topic + " " + earlier
            count = config.get("count", 3)
            checkpoint(len(run.partial) if purpose == "study" else 0, count if purpose == "study" else 1, run.partial)
            with generation_trace.timed("retrieval", stage="Retrieving transcript evidence"):
                sources, method = generative.context(worker.storage / meeting.id, evidence, query,
                                                     category=generative.intent(topic))
            if purpose == "assistant":
                result = generative.answer(provider, sources, topic, language, method, config["general_knowledge"], earlier)
                checkpoint(1, 1, [])
                usable = bool(result["answer"] or result.get("general_knowledge") or result.get("extractive_evidence")
                              or result.get("limitation"))
            else:
                result = generative.study(provider, sources, config["study_kind"], topic, language, method, count=count,
                    difficulty=config.get("difficulty", "medium"), full_evidence=evidence, previous=run.partial,
                    progress=lambda cards: checkpoint(len(cards), count, cards))
                usable = bool(result["cards"])
            partial = result["quality"] != "supported"
        with worker.sessions.begin() as session:
            current = session.get(Generation, identifier)
            if current and current.status == "running" and not worker.stop.is_set():
                if fingerprint(transcript(session, current.meeting_id)) != run.revision:
                    raise ProviderError("The transcript changed. Generate a new report from the current text.")
                current.result = result
                current.status = ("partial" if partial else "ready") if usable else "failed"
                current.error = None if usable else result.get("limitation") or (
                    "The model did not produce a supported response. Review the transcript excerpts or retry.")
                current.stage = {"partial": "Partial results available", "ready": "Completed", "failed": "Failed"}[current.status]
                current.partial = current.partial if purpose in {"study", "report"} and current.status == "partial" else []
                current.diagnostics = trace.summary()
                current.elapsed = round(run.elapsed + perf_counter() - started, 2)
    except InterruptedError:
        with worker.sessions.begin() as session:
            current = session.get(Generation, identifier)
            if current and current.status in {"cancelled", "queued"}:
                current.elapsed = round(run.elapsed + perf_counter() - started, 2)
                current.diagnostics = trace.summary()
    except Exception as error:
        if not isinstance(error, ProviderError):
            LOGGER.exception("Generation job %s failed", identifier)
        with worker.sessions.begin() as session:
            current = session.get(Generation, identifier)
            if current and current.status == "running":
                current.status = "failed"
                current.stage = "Failed"
                current.diagnostics = trace.summary()
                current.error = str(error) if isinstance(error, ProviderError) else "Generation failed. Check the backend log and retry."
                current.elapsed = round(run.elapsed + perf_counter() - started, 2)
    finally:
        generation_trace.active.reset(token)
