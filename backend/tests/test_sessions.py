import pytest

from streamscout.errors import ScoutError
from streamscout.sessions.store import SessionStore
from streamscout.sources.urls import normalize_source


def test_section_boundaries_and_revision():
    store = SessionStore()
    session = store.create(normalize_source("https://youtu.be/abcdefghijk"))
    store.inspected(session.id, {"duration_ms": 5000})
    section = store.add_section(session.id, 1000, 4000, True)
    assert section["revision"] == 1
    changed = store.edit_section(session.id, section["id"], 1, 2000, None, None)
    assert changed["revision"] == 2
    with pytest.raises(ScoutError) as stale:
        store.edit_section(session.id, section["id"], 1, None, 4500, None)
    assert stale.value.code == "REVISION_CONFLICT"
    with pytest.raises(ScoutError) as bad:
        store.add_section(session.id, 4500, 5000, False)
    assert bad.value.code == "INVALID_RANGE"
