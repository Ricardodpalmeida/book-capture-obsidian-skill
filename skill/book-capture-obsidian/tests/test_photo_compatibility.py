"""Core 3.10 support must not select an insecure photo dependency fallback."""
import json
from pathlib import Path
import sys

import pytest
from packaging.markers import default_environment
from packaging.requirements import Requirement

import extract_isbn
import ingest_photo


@pytest.mark.parametrize("version", ["3.10", "3.11", "3.12", "3.14"])
def test_photo_dependency_markers(version):
    path = Path(__file__).resolve().parents[1] / "requirements.txt"
    requirements = [Requirement(line) for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")]
    env = {**default_environment(), "python_version": version, "python_full_version": version + ".0"}
    selected = {r.name.lower(): str(r.specifier) for r in requirements if r.marker is None or r.marker.evaluate(env)}
    assert selected["requests"] == "==2.34.2"
    if version == "3.10":
        assert set(selected) == {"requests"}  # pytesseract cannot pull Pillow indirectly.
    else:
        assert selected == {"requests": "==2.34.2", "pillow": "==13.0.0", "pyzbar": "==0.1.9", "pytesseract": "==0.3.13"}


def test_unsupported_photo_runtime_never_reads_or_decodes(monkeypatch, tmp_path):
    monkeypatch.setattr(extract_isbn, "_photo_python_supported", lambda: False, raising=False)
    def forbidden(*args, **kwargs):
        raise AssertionError("no file access, backend, metadata request or write on unsupported Python")
    monkeypatch.setattr(extract_isbn.os.path, "isfile", forbidden)
    monkeypatch.setattr(extract_isbn, "_decode_with_zbarimg", forbidden)
    monkeypatch.setattr(extract_isbn, "_decode_with_pyzbar", forbidden)
    monkeypatch.setattr(extract_isbn, "_run_ocr", forbidden)
    monkeypatch.setattr(ingest_photo, "resolve_book_metadata", forbidden)
    monkeypatch.setattr(ingest_photo, "upsert_note", forbidden)
    result = extract_isbn.extract_isbn_from_image("synthetic.jpg")
    assert not result["ok"] and "Python 3.11" in result["error"]
    assert "setup.sh" in result["error"] and "ISBN" in result["error"]
    result = ingest_photo.ingest_book_photo("synthetic.jpg", str(tmp_path), "Books")
    assert not result["ok"] and "Python 3.11" in result["extract"]["error"]
    assert result["metadata"] is None and result["upsert"] is None


def test_unsupported_photo_cli_is_actionable_json(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(extract_isbn, "_photo_python_supported", lambda: False, raising=False)
    assert extract_isbn.main(["--image", "synthetic.jpg"]) == 1
    assert "Python 3.11" in json.loads(capsys.readouterr().out)["error"]
    assert ingest_photo.main(["--image", "synthetic.jpg", "--vault-path", str(tmp_path)]) == 1
    assert "Python 3.11" in json.loads(capsys.readouterr().out)["extract"]["error"]


def test_photo_diagnostic_states_runtime_support(monkeypatch):
    monkeypatch.setattr(extract_isbn, "_photo_python_supported", lambda: False, raising=False)
    result = extract_isbn.diagnose_dependencies()
    assert result["photo_python_supported"] is False
    assert "Python 3.11" in result["photo_runtime_error"]


def test_actual_photo_python_support():
    assert extract_isbn._photo_python_supported() == (sys.version_info >= (3, 11))
