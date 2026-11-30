import json
import shutil
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from streamscout.api.app import create_app
from streamscout.errors import ScoutError
from streamscout.jobs.supervisor import Job
from streamscout.media import DISK_RESERVE_BYTES, estimated_export_bytes
from streamscout.sources.urls import normalize_source
from streamscout.storage.cleanup import make_session_dir


def _write_until_cancel(results, cancel, temporary_path: str):
    Path(temporary_path).write_bytes(b"worker owns this file")
    cancel.wait(10)
    results.put(("cancelled", None))


def test_auth_host_and_section_revisions(tmp_path: Path):
    app = create_app(tmp_path / "work", tmp_path / "out", token="test-token")
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/session").status_code == 401
    assert client.get("/api/v1/bootstrap").status_code == 403
    bootstrap = client.get("/api/v1/bootstrap", headers={"X-StreamScout-Client": "1"})
    assert bootstrap.status_code == 200
    assert bootstrap.json() == {"token": "test-token"}
    assert client.get("/api/v1/bootstrap", headers={"X-StreamScout-Client": "1", "Origin": "https://evil.test"}).status_code == 403
    headers = {"Authorization": "Bearer test-token"}
    assert client.get("/api/v1/session", headers=headers).json() is None
    app.state.store.create(normalize_source("https://youtu.be/abcdefghijk"))
    sid = app.state.store.current.id
    app.state.store.inspected(sid, {"duration_ms": 5000, "has_audio": True, "heights": [360]})
    created = client.post(f"/api/v1/sessions/{sid}/sections", json={"start_ms": 0, "end_ms": 3000}, headers=headers)
    assert created.status_code == 201
    section = created.json()
    stale = client.patch(f"/api/v1/sessions/{sid}/sections/{section['id']}",
                         json={"expected_revision": 0, "end_ms": 4000}, headers=headers)
    assert stale.status_code == 409
    hostile = client.get("/api/v1/session", headers={**headers, "Origin": "https://evil.test"})
    assert hostile.status_code == 403
    assert client.get("/api/v1/session", headers={**headers, "Host": "evil.test"}).status_code == 403


def test_create_session_uses_writable_work_root_and_returns_json(tmp_path: Path):
    app = create_app(tmp_path / "work", tmp_path / "out", token="test-token")
    app.state.jobs.submit = lambda kind, session_id, payload: Job("job-1", kind, session_id, payload)
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    headers = {"Authorization": "Bearer test-token", "Idempotency-Key": "one"}
    created = client.post("/api/v1/sessions", headers=headers,
                          json={"source_url": "https://www.twitch.tv/videos/2935956182"})
    assert created.status_code == 202
    assert created.headers["content-type"].startswith("application/json")
    assert created.json()["job_id"] == "job-1"
    assert (tmp_path / "work" / created.json()["session_id"] / ".streamscout-owned").is_file()
    assert client.post("/api/v1/sessions", headers=headers,
                       json={"source_url": "https://www.twitch.tv/videos/2935956182"}).json() == created.json()


def test_unwritable_session_root_has_actionable_json_error(tmp_path: Path):
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="ascii")
    app = create_app(blocked / "work", tmp_path / "out", token="test-token")
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    response = client.post("/api/v1/sessions", headers={
        "Authorization": "Bearer test-token", "Idempotency-Key": "one"},
        json={"source_url": "https://www.twitch.tv/videos/2935956182"})
    assert response.status_code == 503
    assert response.json()["code"] == "WRITE_FAILED"
    assert app.state.store.snapshot() is None


def test_streamed_api_body_is_limited_without_content_length(tmp_path: Path):
    app = create_app(tmp_path / "work", tmp_path / "out", token="test-token")
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    headers = {"Authorization": "Bearer test-token", "Idempotency-Key": "stream",
               "Content-Type": "application/json"}
    response = client.post("/api/v1/sessions", headers=headers,
                           content=iter([b'{"source_url":"', b"x" * 262144, b'"}']))
    assert response.status_code == 413
    assert response.json()["code"] == "BODY_TOO_LARGE"
    assert app.state.store.snapshot() is None


def test_reset_preserves_work_until_shutdown_can_finish(tmp_path: Path, monkeypatch):
    work, output = tmp_path / "work", tmp_path / "out"
    output.mkdir()
    published = output / "published.mp4"
    published.write_bytes(b"keep")
    app = create_app(work, output, token="test-token")
    session = app.state.store.create(normalize_source("https://youtu.be/abcdefghijk"))
    owned = make_session_dir(work, session.id)
    (owned / "partial.mp4").write_bytes(b"in-progress")
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    route = f"/api/v1/sessions/{session.id}/reset"
    body = {"expected_revision": session.revision, "discard_confirmed": True}

    def refuse_shutdown():
        raise ScoutError("CLEANUP_PENDING", "Worker is still stopping.", 409)

    monkeypatch.setattr(app.state.jobs, "shutdown", refuse_shutdown)
    response = client.post(route, json=body, headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 202
    app.state.reset_thread.join(timeout=5)
    assert app.state.reset_error == "Worker is still stopping."
    assert (owned / "partial.mp4").read_bytes() == b"in-progress"
    assert published.read_bytes() == b"keep"
    assert app.state.store.current.status == "closing"

    monkeypatch.setattr(app.state.jobs, "shutdown", lambda: None)
    response = client.post(route, json=body, headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 202
    app.state.reset_thread.join(timeout=5)
    assert not owned.exists()
    assert published.read_bytes() == b"keep"


def test_reset_returns_while_worker_stops_and_deduplicates_cleanup(tmp_path: Path, monkeypatch):
    work, output = tmp_path / "work", tmp_path / "out"
    output.mkdir()
    app = create_app(work, output, token="test-token")
    session = app.state.store.create(normalize_source("https://youtu.be/abcdefghijk"))
    owned = make_session_dir(work, session.id)
    entered, release = threading.Event(), threading.Event()
    calls = []

    def slow_shutdown():
        calls.append(1)
        entered.set()
        assert release.wait(timeout=5)

    monkeypatch.setattr(app.state.jobs, "shutdown", slow_shutdown)
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    route = f"/api/v1/sessions/{session.id}/reset"
    body = {"expected_revision": session.revision, "discard_confirmed": True}
    headers = {"Authorization": "Bearer test-token"}
    try:
        first = client.post(route, json=body, headers=headers)
        assert first.status_code == 202
        assert entered.wait(timeout=5)
        second = client.post(route, json=body, headers=headers)
        assert second.status_code == 202
        assert second.json()["pending"] is True
        assert calls == [1]
        assert owned.exists()
        snapshot = client.get("/api/v1/session", headers=headers).json()
        assert snapshot["status"] == "closing"
        release.set()
        app.state.reset_thread.join(timeout=5)
        assert app.state.store.current is None
        assert not owned.exists()
    finally:
        release.set()


def test_reset_waits_for_spawned_writer_before_deleting_work(tmp_path: Path):
    work, output = tmp_path / "work", tmp_path / "out"
    output.mkdir()
    published = output / "keep.mp4"
    published.write_bytes(b"published")
    app = create_app(work, output, token="test-token")
    session = app.state.store.create(normalize_source("https://youtu.be/abcdefghijk"))
    owned = make_session_dir(work, session.id)
    temporary = owned / "active.tmp"
    supervisor = app.state.jobs
    job = Job("active-writer", "analysis", session.id, {}, state="running")
    supervisor.jobs[job.id] = job
    supervisor.active = job.id
    results = supervisor.context.Queue(maxsize=1)
    progress = supervisor.context.Queue(maxsize=1)
    supervisor.cancel_event = supervisor.context.Event()
    process = supervisor.context.Process(target=_write_until_cancel,
                                         args=(results, supervisor.cancel_event, str(temporary)))
    supervisor.process = process
    process.start()
    monitor = threading.Thread(target=supervisor._monitor,
                               args=(job.id, job.attempt_id, results, progress, process), daemon=True)
    supervisor.monitor_thread = monitor
    monitor.start()
    try:
        until = time.monotonic() + 5
        while not temporary.exists() and time.monotonic() < until:
            time.sleep(0.05)
        assert temporary.read_bytes() == b"worker owns this file"
        client = TestClient(app, base_url="http://127.0.0.1:8765")
        response = client.post(f"/api/v1/sessions/{session.id}/reset",
                               json={"expected_revision": session.revision,
                                     "discard_confirmed": True},
                               headers={"Authorization": "Bearer test-token"})
        assert response.status_code == 202
        app.state.reset_thread.join(timeout=15)
        assert not app.state.reset_thread.is_alive()
        assert job.state == "cancelled"
        assert app.state.store.current is None
        assert not owned.exists()
        assert published.read_bytes() == b"published"
    finally:
        if not process._closed:
            if process.is_alive():
                process.kill()
            process.join(timeout=5)
            process.close()


def test_duplicate_analysis_does_not_replace_running_job(tmp_path: Path):
    app = create_app(tmp_path / "work", tmp_path / "out", token="test-token")
    session = app.state.store.create(normalize_source("https://youtu.be/abcdefghijk"))
    app.state.store.inspected(session.id, {
        "duration_ms": 5000, "has_audio": True, "audio_only": True, "heights": [360],
    })
    original = Job("running-analysis", "analysis", session.id, {}, state="running")
    app.state.jobs.jobs[original.id] = original
    session.analysis_job_id = original.id
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    response = client.post(
        f"/api/v1/sessions/{session.id}/analysis",
        json={"threshold": 50},
        headers={"Authorization": "Bearer test-token"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "ANALYSIS_RUNNING"
    assert session.analysis_job_id == original.id
    assert list(app.state.jobs.jobs) == [original.id]


def test_export_passes_inspected_hls_capability_to_worker(tmp_path: Path):
    app = create_app(tmp_path / "work", tmp_path / "out", token="test-token")
    session = app.state.store.create(normalize_source("https://www.twitch.tv/videos/12345"))
    app.state.store.inspected(session.id, {
        "duration_ms": 5000, "has_audio": True, "heights": [360], "hls_only": True,
    })
    captured = []

    def submit(kind, session_id, payload):
        captured.append(payload)
        return Job("export-job", kind, session_id, payload)

    app.state.jobs.submit = submit
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    headers = {"Authorization": "Bearer test-token"}
    section = client.post(f"/api/v1/sessions/{session.id}/sections",
                          json={"start_ms": 0, "end_ms": 3000}, headers=headers).json()
    response = client.post(f"/api/v1/sessions/{session.id}/exports",
                           json={"section_id": section["id"], "height": 360}, headers=headers)
    assert response.status_code == 202
    assert captured[0]["hls_only"] is True
    assert captured[0]["source_duration_ms"] == 5000
    assert captured[0]["encode_profile"] == "faster"


def test_export_capacity_matches_worker_preflight(tmp_path: Path):
    work, output = tmp_path / "work", tmp_path / "out"
    app = create_app(work, output, token="test-token")
    session = app.state.store.create(normalize_source("https://youtu.be/abcdefghijk"))
    app.state.store.inspected(session.id, {
        "duration_ms": 60000, "has_audio": True, "heights": [360, 1080],
    })
    section = app.state.store.add_section(session.id, 0, 60000, True)
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    route = f"/api/v1/sessions/{session.id}/sections/{section['id']}/export-capacity"
    headers = {"Authorization": "Bearer test-token"}
    response = client.get(route, headers=headers)
    assert response.status_code == 200
    estimate = response.json()
    assert estimate["estimated_copy_bytes"] == estimated_export_bytes(60000, 1080)
    assert estimate["work_required_bytes"] == DISK_RESERVE_BYTES + 2 * estimate["estimated_copy_bytes"]
    assert estimate["enough_space"] == (shutil.disk_usage(work).free >= estimate["work_required_bytes"])
    lower = client.get(route + "?height=360", headers=headers).json()
    assert lower["work_required_bytes"] < estimate["work_required_bytes"]
    assert client.get(route + "?height=720", headers=headers).status_code == 422


def test_duplicate_export_reuses_active_and_verified_published_job(tmp_path: Path):
    output = tmp_path / "out"
    output.mkdir()
    app = create_app(tmp_path / "work", output, token="test-token")
    session = app.state.store.create(normalize_source("https://youtu.be/abcdefghijk"))
    app.state.store.inspected(session.id, {
        "duration_ms": 5000, "has_audio": True, "heights": [360], "hls_only": False,
    })
    section = app.state.store.add_section(session.id, 0, 3000, True)
    submitted = []

    def submit(kind, session_id, payload):
        job = Job(f"export-{len(submitted) + 1}", kind, session_id, payload, state="running")
        app.state.jobs.jobs[job.id] = job
        submitted.append(job)
        return job

    app.state.jobs.submit = submit
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    route = f"/api/v1/sessions/{session.id}/exports"
    headers = {"Authorization": "Bearer test-token"}
    body = {"section_id": section["id"], "height": 360}
    first = client.post(route, json=body, headers=headers).json()
    repeated = client.post(route, json=body, headers=headers).json()
    assert repeated == {"job_id": first["job_id"], "state": "running", "reused": True}
    assert len(submitted) == 1

    saved = output / f"section-0-3000-{'a' * 32}.mp4"
    saved.write_bytes(b"validated-media")
    saved.with_suffix(".json").write_text(json.dumps({
        "final_filename": saved.name,
        "source_url": session.source.canonical_url,
        "source_start_ms": 0, "source_end_ms": 3000, "requested_height": 360,
        "encode_profile": "faster",
    }), encoding="utf-8")
    submitted[0].state = "succeeded"
    submitted[0].payload = {}  # A restored job retains its result and sidecar, not its work payload.
    submitted[0].result = {"path": str(saved), "bytes": saved.stat().st_size}
    repeated = client.post(route, json=body, headers=headers).json()
    assert repeated["job_id"] == first["job_id"]
    assert repeated["reused"] is True
    assert len(submitted) == 1

    different_profile = client.post(route, json={**body, "encode_profile": "standard"},
                                    headers=headers).json()
    assert different_profile["job_id"] == "export-2"
    assert len(submitted) == 2

    saved.with_suffix(".json").unlink()
    replacement = client.post(route, json=body, headers=headers).json()
    assert replacement["job_id"] == "export-3"
    assert len(submitted) == 3


def test_remove_section_accepts_bodyless_delete_and_preserves_duplicate_range(tmp_path: Path):
    app = create_app(tmp_path / "work", tmp_path / "out", token="test-token")
    session = app.state.store.create(normalize_source("https://youtu.be/abcdefghijk"))
    app.state.store.inspected(session.id, {"duration_ms": 5000})
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    headers = {"Authorization": "Bearer test-token"}
    route = f"/api/v1/sessions/{session.id}/sections"
    first = client.post(route, json={"start_ms": 0, "end_ms": 3000}, headers=headers).json()
    second = client.post(route, json={"start_ms": 0, "end_ms": 3000}, headers=headers).json()

    removed = client.delete(f"{route}/{first['id']}", params={"expected_revision": first["revision"]}, headers=headers)
    assert removed.status_code == 200
    assert removed.json() == {"id": first["id"], "removed": True}
    assert [item["id"] for item in app.state.store.snapshot()["sections"]] == [second["id"]]

    stale = client.delete(f"{route}/{second['id']}", params={"expected_revision": 0}, headers=headers)
    assert stale.status_code == 409
    assert stale.json()["code"] == "REVISION_CONFLICT"
    compatible = client.request("DELETE", f"{route}/{second['id']}", params={"expected_revision": second["revision"]}, json={}, headers=headers)
    assert compatible.status_code == 200
    assert app.state.store.snapshot()["sections"] == []


def test_export_job_list_and_authenticated_file_download(tmp_path: Path):
    output = tmp_path / "out"
    output.mkdir()
    saved = output / "section.mp4"
    saved.write_bytes(b"example-mp4-bytes")
    app = create_app(tmp_path / "work", output, token="test-token")
    session = app.state.store.create(normalize_source("https://youtu.be/abcdefghijk"))
    job = Job("export-1", "export", session.id, {}, state="succeeded",
              result={"path": str(saved), "filename": saved.name, "bytes": saved.stat().st_size})
    app.state.jobs.jobs[job.id] = job
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    headers = {"Authorization": "Bearer test-token"}

    assert client.get("/api/v1/jobs", headers=headers).json()[0]["id"] == job.id
    assert client.get(f"/api/v1/jobs/{job.id}/file").status_code == 401
    response = client.get(f"/api/v1/jobs/{job.id}/file", headers=headers)
    assert response.status_code == 200
    assert response.content == b"example-mp4-bytes"
    assert "attachment" in response.headers["content-disposition"]
    partial = client.get(f"/api/v1/jobs/{job.id}/file", headers={**headers, "Range": "bytes=2-4"})
    assert partial.status_code == 206
    assert partial.content == b"amp"

    job.result["path"] = str(tmp_path / "outside.mp4")
    (tmp_path / "outside.mp4").write_bytes(b"outside")
    assert client.get(f"/api/v1/jobs/{job.id}/file", headers=headers).status_code == 404



def test_application_shutdown_stops_supervisor(tmp_path: Path, monkeypatch):
    app = create_app(tmp_path / "work", tmp_path / "out")
    stopped = []
    monkeypatch.setattr(app.state.jobs, "shutdown", lambda: stopped.append(True))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert client.get("/health").status_code == 200
        assert not stopped
    assert stopped == [True]
