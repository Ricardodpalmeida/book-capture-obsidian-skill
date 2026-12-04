from __future__ import annotations

import os
import sys
from pathlib import Path
import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


@pytest.fixture(autouse=True)
def isolated_book_capture_environment(monkeypatch, tmp_path):
    # Inspect names only, never host setting/credential values.
    for key in list(os.environ):
        if key.startswith("BOOK_CAPTURE_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("BOOK_CAPTURE_CACHE_DIR", str(tmp_path / "metadata-cache"))
