from pathlib import Path

from streamscout.diagnostics import certificate_health


def test_doctor_detects_damaged_ca_bundle(tmp_path: Path, monkeypatch):
    bundle = tmp_path / "cacert.pem"
    bundle.write_bytes(b"not a certificate")
    monkeypatch.setattr("streamscout.diagnostics.certifi.where", lambda: str(bundle))
    assert certificate_health() == {"available": False, "certificate_count": 0}
