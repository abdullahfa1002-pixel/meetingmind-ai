"""Diagnostics for a single generation. Public events carry counts and reason codes only."""
import json
import os
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter, sleep

import psutil


active = ContextVar("generation_trace", default=None)


class Trace:
    def __init__(self, storage, identifier, update, check):
        self.raw_path = storage / "logs" / f"generation-{identifier}.private.jsonl"
        self.update = update
        self.check = check
        self.times = Counter()
        self.reasons = Counter()
        self.events = []
        self.requests = []
        self.process_peak = 0
        self.runner_peak = 0
        self.minimum_free = float("inf")
        self.runner = None
        self.last_sample = 0.0
        self.last_check = 0.0

    def sample(self):
        if perf_counter() - self.last_sample < 0.4:
            return
        self.last_sample = perf_counter()
        self.process_peak = max(self.process_peak, psutil.Process().memory_info().rss / 2**20)
        self.minimum_free = min(self.minimum_free, psutil.virtual_memory().available / 2**20)
        if self.runner:
            try:
                self.runner_peak = max(self.runner_peak, self.runner.memory_info().rss / 2**20)
            except psutil.Error:
                self.runner = None

    def summary(self):
        self.sample()
        return {"seconds": {key: round(value, 3) for key, value in self.times.items()},
                "rejections": dict(self.reasons), "recent_rejections": self.events[-60:],
                "requests": self.requests[-80:], "backend_peak_sample_mib": round(self.process_peak),
                "runner_peak_sample_mib": round(self.runner_peak),
                "minimum_available_sample_mib": round(self.minimum_free)}


def reject(reason):
    if trace := active.get():
        trace.reasons[reason] += 1
        trace.events.append(reason)
    return False


def request_metadata(**event):
    if trace := active.get():
        trace.requests.append(event)


def raw(provider, **event):
    trace = active.get()
    if trace is None or provider not in {"local", "ollama"} or os.getenv("MM_GENERATION_PRIVATE_DEBUG") != "1":
        return
    try:
        trace.raw_path.parent.mkdir(parents=True, exist_ok=True)
        if trace.raw_path.exists() and trace.raw_path.stat().st_size >= 4_000_000:
            return
        with trace.raw_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False)[:200_000] + "\n")
    except OSError:
        reject("private_debug_write_failed")


def check():
    if trace := active.get():
        now = perf_counter()
        if now - trace.last_check >= 0.25:
            trace.check()
            trace.last_check = now
        trace.sample()


def pause(seconds):
    deadline = perf_counter() + seconds
    while perf_counter() < deadline:
        check()
        sleep(min(0.25, max(0, deadline - perf_counter())))


@contextmanager
def timed(name, *, stage=None):
    trace = active.get()
    start = perf_counter()
    if trace and stage:
        trace.update(stage)
    try:
        yield
    finally:
        if trace:
            trace.times[name] += perf_counter() - start
            trace.sample()
