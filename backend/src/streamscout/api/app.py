import hashlib
import json
import logging
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from streamscout.diagnostics import collect
from streamscout.errors import ScoutError
from streamscout.jobs.supervisor import JobSupervisor
from streamscout.media import export_capacity, prune_abandoned_stages, reconcile_sidecars
from streamscout.sessions.store import SessionStore
from streamscout.sources.urls import normalize_source
from streamscout.storage.cleanup import clean_session_dir, make_session_dir


def completed_export_matches(job, payload: dict, output_root: Path) -> bool:
    """Reuse only a present published file whose provenance matches this request."""
    if job.state != "succeeded" or not job.result:
        return False
    try:
        root = output_root.resolve(strict=True)
        media = Path(job.result["path"])
        if media.is_symlink() or media.is_junction():
            return False
        media = media.resolve(strict=True)
        if media.parent != root or not media.is_file():
            return False
        if media.stat().st_size != job.result.get("bytes"):
            return False
        sidecar = media.with_suffix(".json")
        if sidecar.is_symlink() or sidecar.is_junction() or sidecar.stat().st_size > 1_000_000:
            return False
        manifest = json.loads(sidecar.read_text(encoding="utf-8"))
        return (manifest.get("final_filename") == media.name
                and manifest.get("source_url") == payload["url"]
                and manifest.get("source_start_ms") == payload["start_ms"]
                and manifest.get("source_end_ms") == payload["end_ms"]
                and manifest.get("requested_height") == payload["height"]
                and manifest.get("encode_profile", "standard") == payload["encode_profile"])
    except (OSError, ValueError, TypeError, KeyError):
        return False


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateSession(StrictModel):
    source_url: str = Field(max_length=2048)


class NewSection(StrictModel):
    start_ms: int
    end_ms: int
    selected: bool = False


class EditSection(StrictModel):
    expected_revision: int
    start_ms: int | None = None
    end_ms: int | None = None
    selected: bool | None = None


class ResetSession(StrictModel):
    expected_revision: int
    discard_confirmed: bool


class AnalysisRequest(StrictModel):
    threshold: int = Field(default=50, ge=20, le=80)
    degraded_retrieval_confirmed: bool = False


class ExportRequest(StrictModel):
    section_id: str
    height: int | None = None
    encode_profile: Literal["faster", "standard"] = "faster"


def create_app(work_root: Path, output_root: Path, token: str | None = None, port: int = 8765) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            with app.state.operation_lock:
                reset = app.state.reset_thread
            if reset is not None:
                await run_in_threadpool(reset.join, 25)
                if reset.is_alive():
                    raise RuntimeError("Session reset did not finish before shutdown.")
            await run_in_threadpool(app.state.jobs.shutdown)

    app = FastAPI(title="StreamScout", version="0.1.0", lifespan=lifespan)
    app.state.token = token or secrets.token_urlsafe(32)
    app.state.store = SessionStore()
    app.state.work_root = work_root
    app.state.output_root = output_root
    app.state.operation_lock = threading.RLock()
    app.state.reset_thread = None
    app.state.reset_error = None
    app.state.download_tickets: dict[str, tuple[str, float]] = {}
    app.state.ticket_lock = threading.Lock()
    recovered = reconcile_sidecars(output_root)
    if recovered:
        logging.getLogger(__name__).info("Recovered %d StreamScout output sidecars.", recovered)
    pruned = prune_abandoned_stages(output_root)
    if pruned:
        logging.getLogger(__name__).info("Removed %d abandoned StreamScout stages.", pruned)

    def job_finished(job):
        if job.kind == "inspect":
            try:
                app.state.store.inspected(job.session_id, job.result if job.state == "succeeded" else None)
            except ScoutError:
                pass
        elif job.kind == "analysis" and job.state == "succeeded":
            try:
                app.state.store.analyzed(job.session_id, job.result)
            except ScoutError:
                pass

    app.state.jobs = JobSupervisor(job_finished)

    @app.exception_handler(ScoutError)
    async def scout_error(request: Request, exc: ScoutError):
        return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        diagnostic_id = secrets.token_hex(6)
        logging.getLogger(__name__).error("Unhandled %s (%s)", type(exc).__name__, diagnostic_id)
        return JSONResponse(status_code=500, content={
            "code": "INTERNAL_ERROR",
            "message": "The local service encountered an unexpected error. Please retry or restart it.",
            "diagnostic_id": diagnostic_id,
        })

    @app.middleware("http")
    async def protect(request: Request, call_next):
        host = request.headers.get("host", "")
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if host not in allowed:
            return JSONResponse(status_code=403, content={"code": "BAD_HOST"})
        if request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin and origin not in {f"http://{host}"}:
                return JSONResponse(status_code=403, content={"code": "BAD_ORIGIN"})
            if request.url.path == "/api/v1/bootstrap":
                if request.headers.get("x-streamscout-client") != "1":
                    return JSONResponse(status_code=403, content={"code": "BAD_CLIENT"})
            elif request.headers.get("authorization") != f"Bearer {app.state.token}":
                file_match = re.fullmatch(r"/api/v1/jobs/([0-9a-fA-F-]+)/file", request.url.path)
                ticket_valid = False
                if request.method == "GET" and file_match:
                    ticket = request.cookies.get("streamscout-download")
                    with app.state.ticket_lock:
                        grant = app.state.download_tickets.get(ticket)
                        if grant and grant[1] <= time.monotonic():
                            app.state.download_tickets.pop(ticket, None)
                        elif grant and grant[0] == file_match.group(1):
                            ticket_valid = True
                if not ticket_valid:
                    return JSONResponse(status_code=401, content={"code": "UNAUTHORIZED"})
            if request.method in {"POST", "PATCH", "PUT", "DELETE"}:
                declared_length = request.headers.get("content-length")
                try:
                    content_length = int(declared_length) if declared_length is not None else None
                except ValueError:
                    return JSONResponse(status_code=400, content={"code": "BAD_CONTENT_LENGTH"})
                if content_length is not None and content_length < 0:
                    return JSONResponse(status_code=400, content={"code": "BAD_CONTENT_LENGTH"})
                if content_length is not None and content_length > 262144:
                    return JSONResponse(status_code=413, content={"code": "BODY_TOO_LARGE"})
                json_body = request.headers.get("content-type", "").split(";", 1)[0] == "application/json"
                if not json_body and (request.method != "DELETE" or
                                      (content_length is not None and content_length > 0) or
                                      request.headers.get("transfer-encoding")):
                    return JSONResponse(status_code=415, content={"code": "JSON_REQUIRED"})
                received = bytearray()
                async for chunk in request.stream():
                    if len(received) + len(chunk) > 262144:
                        return JSONResponse(status_code=413, content={"code": "BODY_TOO_LARGE"})
                    received.extend(chunk)
                if received and not json_body:
                    return JSONResponse(status_code=415, content={"code": "JSON_REQUIRED"})
                request._body = bytes(received)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/v1/bootstrap")
    def bootstrap():
        return {"token": app.state.token}

    @app.get("/api/v1/diagnostics")
    def diagnostics():
        return collect()

    @app.get("/api/v1/session")
    def current_session():
        snapshot = app.state.store.snapshot()
        if snapshot is not None and snapshot["status"] == "closing":
            snapshot["reset_error"] = app.state.reset_error
        return snapshot

    @app.post("/api/v1/sessions", status_code=202)
    def create_session(body: CreateSession, idempotency_key: str = Header()):
        with app.state.operation_lock:
            source = normalize_source(body.source_url)
            body_hash = hashlib.sha256(source.canonical_url.encode()).hexdigest()
            old = app.state.store.idempotency.get(idempotency_key)
            if old:
                if old[0] != body_hash:
                    raise ScoutError("IDEMPOTENCY_CONFLICT", "Key already used for another request.", 409)
                return old[1]
            if len(app.state.store.idempotency) >= 1000:
                raise ScoutError("IDEMPOTENCY_LIMIT", "Start a new backend instance to clear old keys.", 409)
            session = app.state.store.create(source)
            try:
                make_session_dir(work_root, session.id)
                job = app.state.jobs.submit("inspect", session.id, vars(source))
                session.inspection_job_id = job.id
            except OSError as exc:
                app.state.store.current = None
                raise ScoutError("WRITE_FAILED", "The session work directory is not writable.", 503) from exc
            except Exception:
                app.state.store.current = None
                raise
            result = {"session_id": session.id, "job_id": job.id, "state": job.state}
            app.state.store.idempotency[idempotency_key] = (body_hash, result)
            return result

    @app.get("/api/v1/sessions/{session_id}")
    def get_session(session_id: str):
        with app.state.store.lock:
            return app.state.store.require(session_id).as_dict()

    @app.post("/api/v1/sessions/{session_id}/sections", status_code=201)
    def add_section(session_id: str, body: NewSection):
        return app.state.store.add_section(session_id, body.start_ms, body.end_ms, body.selected)

    @app.post("/api/v1/sessions/{session_id}/analysis", status_code=202)
    def start_analysis(session_id: str, body: AnalysisRequest):
        with app.state.operation_lock:
            with app.state.store.lock:
                session = app.state.store.require(session_id)
                if session.status != "ready" or not session.metadata or not session.metadata["has_audio"]:
                    raise ScoutError("NO_AUDIO", "Analysis requires an available audio track.", 409)
                if not session.metadata["audio_only"] and not body.degraded_retrieval_confirmed:
                    raise ScoutError("CONFIRM_REQUIRED", "This source requires downloading a low-resolution video rendition for audio analysis.", 409)
                payload = {"url": session.source.canonical_url,
                           "duration_ms": session.metadata["duration_ms"],
                           "work": str(work_root / session.id), "threshold": body.threshold,
                           "audio_only": session.metadata["audio_only"]}
            job = app.state.jobs.submit("analysis", session_id, payload)
            with app.state.store.lock:
                session = app.state.store.require(session_id)
                session.analysis_job_id = job.id
                session.revision += 1
            return {"job_id": job.id, "state": job.state}

    @app.post("/api/v1/sessions/{session_id}/exports", status_code=202)
    def start_export(session_id: str, body: ExportRequest):
        with app.state.operation_lock:
            with app.state.store.lock:
                session = app.state.store.require(session_id)
                if session.status != "ready" or not session.metadata:
                    raise ScoutError("SOURCE_UNAVAILABLE", "Inspect the source first.", 409)
                section = session.sections.get(body.section_id)
                if not section:
                    raise ScoutError("NOT_FOUND", "Section not found.", 404)
                heights = session.metadata["heights"]
                if body.height is not None and body.height not in heights:
                    raise ScoutError("FORMAT_UNAVAILABLE", "Choose an available source resolution.")
                payload = {"url": session.source.canonical_url, "start_ms": section.start_ms,
                           "end_ms": section.end_ms, "height": body.height,
                           "encode_profile": body.encode_profile,
                           "hls_only": session.metadata.get("hls_only", False),
                           "source_has_audio": session.metadata["has_audio"],
                           "source_duration_ms": session.metadata["duration_ms"],
                           "estimate_height": body.height or max(heights, default=4320),
                           "work": str(work_root / session.id), "output_root": str(output_root)}
            with app.state.jobs.lock:
                previous = [job for job in app.state.jobs.jobs.values()
                            if job.session_id == session_id and job.kind == "export"]
            matching_keys = ("url", "start_ms", "end_ms", "height", "encode_profile", "hls_only",
                             "source_duration_ms", "source_has_audio")
            for job in reversed(previous):
                if job.state in {"queued", "running"} and all(
                    job.payload.get(key) == payload[key] for key in matching_keys
                ):
                    return {"job_id": job.id, "state": job.state, "reused": True}
                if completed_export_matches(job, payload, output_root):
                    return {"job_id": job.id, "state": job.state, "reused": True}
            job = app.state.jobs.submit("export", session_id, payload)
            return {"job_id": job.id, "state": job.state}

    @app.get("/api/v1/sessions/{session_id}/sections/{section_id}/export-capacity")
    def get_export_capacity(session_id: str, section_id: str, height: int | None = None):
        with app.state.store.lock:
            session = app.state.store.require(session_id)
            if session.status != "ready" or not session.metadata:
                raise ScoutError("SOURCE_UNAVAILABLE", "Inspect the source first.", 409)
            section = session.sections.get(section_id)
            if not section:
                raise ScoutError("NOT_FOUND", "Section not found.", 404)
            heights = session.metadata["heights"]
            if height is not None and height not in heights:
                raise ScoutError("FORMAT_UNAVAILABLE", "Choose an available source resolution.")
            duration_ms = section.end_ms - section.start_ms
            estimate_height = height or max(heights, default=4320)
        work = work_root / session_id
        work.mkdir(parents=True, exist_ok=True)
        output_root.mkdir(parents=True, exist_ok=True)
        return export_capacity(work, output_root, duration_ms, estimate_height)

    @app.patch("/api/v1/sessions/{session_id}/sections/{section_id}")
    def edit_section(session_id: str, section_id: str, body: EditSection):
        return app.state.store.edit_section(session_id, section_id, body.expected_revision,
                                            body.start_ms, body.end_ms, body.selected)

    @app.delete("/api/v1/sessions/{session_id}/sections/{section_id}")
    def remove_section(session_id: str, section_id: str, expected_revision: int):
        app.state.store.remove_section(session_id, section_id, expected_revision)
        return {"id": section_id, "removed": True}

    @app.get("/api/v1/jobs/{job_id}")
    def get_job(job_id: str):
        return app.state.jobs.get(job_id).as_dict()

    @app.get("/api/v1/jobs")
    def list_jobs():
        with app.state.store.lock:
            session_id = app.state.store.current.id if app.state.store.current else None
        if not session_id:
            return []
        with app.state.jobs.lock:
            return [job.as_dict() for job in app.state.jobs.jobs.values()
                    if job.session_id == session_id]

    @app.get("/api/v1/jobs/{job_id}/file")
    def download_job_file(job_id: str):
        job = app.state.jobs.get(job_id)
        if job.kind != "export" or job.state != "succeeded" or not job.result:
            raise ScoutError("OUTPUT_UNAVAILABLE", "The MP4 is not ready to download.", 409)
        try:
            root = output_root.resolve(strict=True)
            file = Path(job.result["path"]).resolve(strict=True)
        except (OSError, KeyError) as exc:
            raise ScoutError("OUTPUT_MISSING", "The saved MP4 could not be found.", 404) from exc
        if file.parent != root or file.suffix.lower() != ".mp4" or not file.is_file():
            raise ScoutError("OUTPUT_MISSING", "The saved MP4 could not be found.", 404)
        return FileResponse(file, media_type="video/mp4", filename=file.name)

    @app.post("/api/v1/jobs/{job_id}/download-ticket")
    def create_download_ticket(job_id: str, response: Response):
        job = app.state.jobs.get(job_id)
        if job.kind != "export" or job.state != "succeeded" or not job.result:
            raise ScoutError("OUTPUT_UNAVAILABLE", "The MP4 is not ready to download.", 409)
        filename = job.result.get("filename") or Path(job.result["path"]).name
        ticket = secrets.token_urlsafe(32)
        expiry = time.monotonic() + 300
        with app.state.ticket_lock:
            now = time.monotonic()
            for old_ticket, (_, old_expiry) in list(app.state.download_tickets.items()):
                if old_expiry <= now:
                    app.state.download_tickets.pop(old_ticket, None)
            if len(app.state.download_tickets) >= 256:
                raise ScoutError("DOWNLOAD_LIMIT", "Wait for an earlier download ticket to expire.", 429)
            app.state.download_tickets[ticket] = (job_id, expiry)
        response.set_cookie(
            "streamscout-download", ticket, max_age=300, httponly=True,
            samesite="strict", secure=False, path=f"/api/v1/jobs/{job_id}/file",
        )
        return {"filename": filename, "download_url": f"/api/v1/jobs/{job_id}/file"}

    @app.post("/api/v1/jobs/{job_id}/cancel", status_code=202)
    def cancel_job(job_id: str):
        return app.state.jobs.cancel(job_id).as_dict()

    @app.post("/api/v1/sessions/{session_id}/reset", status_code=202)
    def reset_session(session_id: str, body: ResetSession):
        if not body.discard_confirmed:
            raise ScoutError("CONFIRM_REQUIRED", "Confirm that unfinished work can be discarded.", 409)
        with app.state.operation_lock:
            with app.state.store.lock:
                session = app.state.store.require(session_id)
                if session.revision != body.expected_revision:
                    raise ScoutError("REVISION_CONFLICT", "Refresh the session before resetting.", 409)
                session.status = "closing"
            if app.state.reset_thread is not None and app.state.reset_thread.is_alive():
                return {"reset": True, "pending": True}
            app.state.reset_error = None

            def finish_reset():
                try:
                    app.state.jobs.shutdown()
                    clean_session_dir(work_root, session_id, output_root)
                    with app.state.operation_lock:
                        with app.state.store.lock:
                            app.state.store.current = None
                            app.state.store.idempotency.clear()
                        app.state.jobs = JobSupervisor(job_finished)
                except ScoutError as exc:
                    app.state.reset_error = exc.message
                except Exception:
                    logging.getLogger(__name__).exception("Session reset failed")
                    app.state.reset_error = "Reset could not finish. Retry after the active job stops."

            app.state.reset_thread = threading.Thread(target=finish_reset, daemon=True)
            app.state.reset_thread.start()
        return {"reset": True, "pending": True}

    frontend = Path(__file__).resolve().parents[4] / "frontend" / "dist"

    @app.get("/")
    def index():
        if not (frontend / "index.html").is_file():
            raise ScoutError("FRONTEND_MISSING", "Build the frontend before starting the app.", 503)
        return FileResponse(frontend / "index.html")

    @app.get("/assets/{filename}")
    def asset(filename: str):
        if "/" in filename or "\\" in filename or not (frontend / "assets" / filename).is_file():
            raise ScoutError("NOT_FOUND", "Asset not found.", 404)
        return FileResponse(frontend / "assets" / filename)

    return app
