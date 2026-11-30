import threading
import uuid
from dataclasses import dataclass, field

from streamscout.errors import ScoutError
from streamscout.sources.urls import SourceRef


@dataclass
class Section:
    id: str
    start_ms: int
    end_ms: int
    selected: bool = False
    revision: int = 1

    def as_dict(self) -> dict:
        return vars(self).copy()


@dataclass
class Session:
    id: str
    source: SourceRef
    status: str = "inspecting"
    revision: int = 1
    metadata: dict | None = None
    sections: dict[str, Section] = field(default_factory=dict)
    candidates: list[dict] = field(default_factory=list)
    analyzed_ms: int = 0
    analysis_job_id: str | None = None
    inspection_job_id: str | None = None

    def as_dict(self) -> dict:
        return {
            "id": self.id, "source": vars(self.source), "status": self.status,
            "revision": self.revision, "metadata": self.metadata,
            "sections": [s.as_dict() for s in self.sections.values()],
            "candidates": self.candidates, "analyzed_ms": self.analyzed_ms,
            "analysis_job_id": self.analysis_job_id,
            "inspection_job_id": self.inspection_job_id,
        }


class SessionStore:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.current: Session | None = None
        self.idempotency: dict[str, tuple[str, dict]] = {}

    def snapshot(self) -> dict | None:
        with self.lock:
            return self.current.as_dict() if self.current else None

    def require(self, session_id: str) -> Session:
        if not self.current or self.current.id != session_id:
            raise ScoutError("NOT_FOUND", "Session not found.", 404)
        return self.current

    def create(self, source: SourceRef) -> Session:
        with self.lock:
            if self.current:
                raise ScoutError("SESSION_EXISTS", "Reset the current session first.", 409)
            self.current = Session(str(uuid.uuid4()), source)
            return self.current

    def inspected(self, session_id: str, metadata: dict | None) -> None:
        with self.lock:
            session = self.require(session_id)
            if session.status == "closing":
                return
            session.metadata = metadata
            session.status = "ready" if metadata else "failed"
            session.revision += 1

    def analyzed(self, session_id: str, result: dict) -> None:
        with self.lock:
            session = self.require(session_id)
            session.candidates = result["candidates"]
            session.analyzed_ms = result["analyzed_ms"]
            session.revision += 1

    def add_section(self, session_id: str, start_ms: int, end_ms: int, selected: bool) -> dict:
        with self.lock:
            session = self.require(session_id)
            self._check_range(session, start_ms, end_ms)
            if len(session.sections) >= 500:
                raise ScoutError("SECTION_LIMIT", "Remove a range before adding another.", 409)
            section = Section(str(uuid.uuid4()), start_ms, end_ms, selected)
            session.sections[section.id] = section
            session.revision += 1
            return section.as_dict()

    def edit_section(self, session_id: str, section_id: str, expected_revision: int,
                     start_ms: int | None, end_ms: int | None, selected: bool | None) -> dict:
        with self.lock:
            session = self.require(session_id)
            if session.status == "closing":
                raise ScoutError("SESSION_CLOSING", "The session is closing.", 409)
            section = session.sections.get(section_id)
            if not section:
                raise ScoutError("NOT_FOUND", "Section not found.", 404)
            if section.revision != expected_revision:
                raise ScoutError("REVISION_CONFLICT", "Refresh this section before editing.", 409)
            begin = section.start_ms if start_ms is None else start_ms
            end = section.end_ms if end_ms is None else end_ms
            self._check_range(session, begin, end)
            section.start_ms, section.end_ms = begin, end
            if selected is not None:
                section.selected = selected
            section.revision += 1
            session.revision += 1
            return section.as_dict()

    def remove_section(self, session_id: str, section_id: str, expected_revision: int) -> None:
        with self.lock:
            session = self.require(session_id)
            if session.status == "closing":
                raise ScoutError("SESSION_CLOSING", "The session is closing.", 409)
            section = session.sections.get(section_id)
            if not section:
                raise ScoutError("NOT_FOUND", "Section not found.", 404)
            if section.revision != expected_revision:
                raise ScoutError("REVISION_CONFLICT", "Refresh this section before removing.", 409)
            del session.sections[section_id]
            session.revision += 1

    @staticmethod
    def _check_range(session: Session, start_ms: int, end_ms: int) -> None:
        if session.status == "closing":
            raise ScoutError("SESSION_CLOSING", "The session is closing.", 409)
        duration = (session.metadata or {}).get("duration_ms")
        if duration is None or start_ms < 0 or end_ms - start_ms < 1000 or end_ms > duration:
            raise ScoutError("INVALID_RANGE", "Choose a range of at least one second within the source.")
