"""Single supervised worker process with a bounded pending queue."""

import multiprocessing as mp
import queue
import subprocess
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field

from streamscout.analysis import analyze
from streamscout.errors import ScoutError
from streamscout.jobs.windows_job import own_process_tree
from streamscout.media import export_one
from streamscout.sources.metadata import inspect_source
from streamscout.sources.urls import SourceRef


def _work(kind: str, payload: dict, result: mp.Queue, cancel: mp.Event,
          progress_updates: mp.Queue, attempt_id: str) -> None:
    def report_progress(value: dict) -> None:
        try:
            progress_updates.put_nowait(value)
        except queue.Full:
            try:
                progress_updates.get_nowait()
            except queue.Empty:
                pass
            try:
                progress_updates.put_nowait(value)
            except queue.Full:
                pass

    try:
        own_process_tree()
        if cancel.is_set():
            result.put(("cancelled", None))
        elif kind == "inspect":
            value = inspect_source(SourceRef(**payload), cancel=cancel)
            result.put(("succeeded", value))
        elif kind == "analysis":
            value = analyze(payload["url"], payload["duration_ms"],
                            __import__("pathlib").Path(payload["work"]), payload["threshold"],
                            payload["audio_only"], report_progress, cancel=cancel)
            result.put(("succeeded", value))
        elif kind == "export":
            value = export_one(payload["url"], payload["start_ms"], payload["end_ms"],
                               payload["height"], __import__("pathlib").Path(payload["work"]),
                               __import__("pathlib").Path(payload["output_root"]), report_progress,
                               payload.get("hls_only", False), payload.get("source_duration_ms"),
                               payload.get("encode_profile", "faster"),
                               payload.get("estimate_height"), cancel=cancel,
                               attempt_id=attempt_id,
                               source_has_audio=payload.get("source_has_audio", True))
            result.put(("succeeded", value))
        else:
            result.put(("failed", {"code": "UNSUPPORTED_JOB", "message": "Unsupported job type."}))
    except ScoutError as exc:
        result.put(("failed", {"code": exc.code, "message": exc.message}))
    except Exception:  # noqa: BLE001 - subprocess boundary must return a safe error
        result.put(("failed", {"code": "INTERNAL_ERROR", "message": "The job failed unexpectedly."}))


@dataclass
class Job:
    id: str
    kind: str
    session_id: str
    payload: dict
    state: str = "queued"
    attempt_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    result: dict | None = None
    error: dict | None = None
    progress: dict | None = None
    queue_ms: int | None = None
    submitted_at: float = field(default_factory=time.monotonic, repr=False)

    def as_dict(self) -> dict:
        return {k: v for k, v in vars(self).items() if k not in {"payload", "submitted_at"}}


class JobSupervisor:
    def __init__(self, on_finish) -> None:
        self.context = mp.get_context("spawn")
        self.lock = threading.RLock()
        self.jobs: dict[str, Job] = {}
        self.waiting: deque[str] = deque()
        self.active: str | None = None
        self.process = None
        self.monitor_thread = None
        self.stop_thread = None
        self.cancel_event = None
        self.on_finish = on_finish
        self.closing = False

    def submit(self, kind: str, session_id: str, payload: dict) -> Job:
        with self.lock:
            if self.closing:
                raise ScoutError("SESSION_CLOSING", "The session is closing.", 409)
            if kind == "analysis" and any(
                job.kind == kind and job.session_id == session_id
                and job.state in {"queued", "running", "cancelling"}
                for job in self.jobs.values()
            ):
                raise ScoutError("ANALYSIS_RUNNING", "Audio analysis is already in progress.", 409)
            if self.active and len(self.waiting) >= 2:
                raise ScoutError("QUEUE_FULL", "Wait for a job to finish.", 409)
            if len(self.jobs) >= 1000:
                raise ScoutError("JOB_LIMIT", "Start a new session before submitting more jobs.", 409)
            job = Job(str(uuid.uuid4()), kind, session_id, payload)
            self.jobs[job.id] = job
            self.waiting.append(job.id)
            self._start_next()
            return job

    def _start_next(self) -> None:
        if self.active or not self.waiting or self.closing:
            return
        job = self.jobs[self.waiting.popleft()]
        self.active = job.id
        job.queue_ms = round((time.monotonic() - job.submitted_at) * 1000)
        job.state = "running"
        results = self.context.Queue(maxsize=1)
        progress_updates = self.context.Queue(maxsize=16)
        self.cancel_event = self.context.Event()
        self.stop_thread = None
        if job.kind in {"export", "analysis"}:
            job.progress = {"stage": "starting", "percent": 0}
        self.process = self.context.Process(target=_work,
                                            args=(job.kind, job.payload, results,
                                                  self.cancel_event, progress_updates,
                                                  job.attempt_id))
        try:
            self.process.start()
        except (OSError, RuntimeError, ValueError):
            results.close()
            progress_updates.close()
            job.state = "failed"
            job.error = {"code": "WORKER_START_FAILED",
                         "message": "The worker could not start. Retry the operation."}
            self.active = None
            self.process = None
            self.cancel_event = None
            self.on_finish(job)
            self._start_next()
            return
        self.monitor_thread = threading.Thread(
            target=self._monitor,
            args=(job.id, job.attempt_id, results, progress_updates, self.process),
            daemon=True,
        )
        self.monitor_thread.start()

    def _monitor(self, job_id: str, attempt_id: str, results,
                 progress_updates, process) -> None:
        outcome = None
        while process.is_alive():
            if outcome is None:
                try:
                    outcome = results.get_nowait()
                except queue.Empty:
                    pass
            try:
                update = progress_updates.get(timeout=0.2)
            except queue.Empty:
                continue
            with self.lock:
                job = self.jobs.get(job_id)
                if job and job.attempt_id == attempt_id:
                    job.progress = update
        process.join()
        while True:
            try:
                update = progress_updates.get_nowait()
            except queue.Empty:
                break
            with self.lock:
                job = self.jobs.get(job_id)
                if job and job.attempt_id == attempt_id:
                    job.progress = update
        if outcome is None:
            try:
                outcome = results.get(timeout=0.5)
            except queue.Empty:
                outcome = ("failed", {"code": "WORKER_EXITED",
                                      "message": "The worker exited without a result."})
        state, value = outcome
        stop_thread = None
        owned_process = False
        try:
            with self.lock:
                job = self.jobs[job_id]
                if job.attempt_id != attempt_id:
                    return
                owned_process = self.process is process
                stop_thread = self.stop_thread if owned_process else None
                # A completed publication must remain discoverable even when Cancel
                # raced with delivery of the worker's success result.
                if job.state == "cancelling" and state != "succeeded":
                    state = "cancelled"
                job.state = state
                if state == "succeeded":
                    job.result = value
                    if job.kind == "export":
                        job.progress = {"stage": "complete", "percent": 100}
                elif state == "failed":
                    job.error = value
                if self.active == job_id:
                    self.active = None
                self.on_finish(job)
                self._start_next()
        finally:
            for channel in (results, progress_updates):
                close = getattr(channel, "close", None)
                if close is not None:
                    close()
        if stop_thread is not None:
            stop_thread.join(timeout=21)
        with self.lock:
            if owned_process and not self.closing and (stop_thread is None or not stop_thread.is_alive()):
                process.close()
                if self.process is process:
                    self.process = None
                    self.cancel_event = None

    def get(self, job_id: str) -> Job:
        with self.lock:
            if job_id not in self.jobs:
                raise ScoutError("NOT_FOUND", "Job not found.", 404)
            return self.jobs[job_id]

    def cancel(self, job_id: str) -> Job:
        with self.lock:
            job = self.get(job_id)
            if job.state == "queued":
                self.waiting.remove(job_id)
                job.state = "cancelled"
            elif job.state == "running":
                job.state = "cancelling"
                self.cancel_event.set()
                self.stop_thread = threading.Thread(
                    target=self._force_stop, args=(job_id, self.process), daemon=True)
                self.stop_thread.start()
            return job

    def _force_stop(self, job_id: str, process) -> None:
        process.join(timeout=5)
        if process.is_alive():
            try:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass  # The worker's Job Object still owns its descendants.
            process.join(timeout=5)
        if process.is_alive():
            process.kill()
            process.join(timeout=5)

    def shutdown(self) -> None:
        with self.lock:
            self.closing = True
            for job_id in list(self.waiting):
                self.cancel(job_id)
            if self.active:
                self.cancel(self.active)
            process = self.process
            monitor = self.monitor_thread
            stop_thread = self.stop_thread
        if process:
            process.join(timeout=10)
            if process.is_alive():
                raise ScoutError("CLEANUP_PENDING",
                                 "The worker is still stopping; temporary files were preserved. Retry reset.",
                                 409)
        if monitor:
            monitor.join(timeout=5)
            if monitor.is_alive():
                raise ScoutError("CLEANUP_PENDING",
                                 "The job monitor is still finishing; retry reset.", 409)
        if stop_thread:
            stop_thread.join(timeout=5)
            if stop_thread.is_alive():
                raise ScoutError("CLEANUP_PENDING", "The worker stop helper is still finishing; retry reset.", 409)
        if process and hasattr(process, "close"):
            process.close()
            with self.lock:
                if self.process is process:
                    self.process = None
                    self.cancel_event = None
