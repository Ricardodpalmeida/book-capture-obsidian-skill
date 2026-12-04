"""Synthetic vault regressions: no user vault or live provider access."""
import json
from pathlib import Path

import pytest
import upsert_obsidian_note as writer
from test_upsert import _payload


def test_title_identity_is_idempotent_and_does_not_match_isbn(tmp_path):
    edition = writer.upsert_note(_payload(), str(tmp_path), "Books")
    payload = _payload()
    payload.pop("isbn13")
    first = writer.upsert_note(payload, str(tmp_path), "Books")
    assert first["ok"], first
    assert first["note_path"] != edition["note_path"]
    assert 'capture_key:' in Path(first["note_path"]).read_text()
    again = writer.upsert_note(payload, str(tmp_path), "Books")
    assert again["note_path"] == first["note_path"] and not again["updated"]


def test_summary_heading_cannot_steal_user_boundary(tmp_path):
    payload = _payload()
    payload["metadata"]["description"] = "Intro ## User Notes inline.\n## User Notes\nExternal."
    note = tmp_path / "Books" / "explicit.md"
    assert writer.upsert_note(payload, str(tmp_path), "Books", str(note))["ok"]
    note.write_text(note.read_text() + "\nPersonal.\n## User Notes\nSecond section.\n")
    result = writer.upsert_note(payload, str(tmp_path), "Books", str(note))
    assert result["ok"]
    content = note.read_text()
    assert content.count("Intro") == 1
    assert "Personal.\n## User Notes\nSecond section." in content


def test_dry_run_requires_existing_vault(tmp_path):
    import migrate_goodreads_csv as migration
    csv = tmp_path / "books.csv"
    csv.write_text("Title,Author\nBook,Author\n")
    result = migration.migrate_csv(str(csv), str(tmp_path / "missing"), "Books")
    assert not result["ok"] and "vault" in result["error"]


def test_invalid_utf8_returns_json_error(tmp_path):
    note = tmp_path / "bad.md"
    note.write_bytes(b"\xff")
    result = writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))
    assert not result["ok"]
    assert note.read_bytes() == b"\xff"


@pytest.mark.parametrize("operation", ["fsync", "replace", "link"])
def test_publication_fault_keeps_source(tmp_path, monkeypatch, operation):
    import common_atomic
    first = writer.upsert_note(_payload(), str(tmp_path), "Books")
    source = Path(first["note_path"])
    before = source.read_bytes()
    payload = _payload("Renamed") if operation == "link" else _payload()
    payload["metadata"]["description"] = "Changed."
    def fail(*args, **kwargs):
        raise OSError("injected publication failure")
    monkeypatch.setattr(common_atomic.os, operation, fail)
    result = writer.upsert_note(payload, str(tmp_path), "Books")
    assert not result["ok"] and not result.get("published")
    assert source.read_bytes() == before
    assert list(tmp_path.rglob("*.tmp")) == []
    assert list(tmp_path.rglob("*.md")) == [source]


def test_rename_collision_is_refused(tmp_path):
    first = writer.upsert_note(_payload(), str(tmp_path), "Books")
    source = Path(first["note_path"])
    payload = _payload("Renamed")
    destination = source.with_name(writer._candidate_filename(writer._prepare_metadata(payload)[2]))
    destination.write_text("Unrelated handwritten note.")
    before = source.read_bytes()
    result = writer.upsert_note(payload, str(tmp_path), "Books")
    assert not result["ok"] and "already exists" in result["error"]
    assert source.read_bytes() == before
    assert destination.read_text() == "Unrelated handwritten note."


def test_cleanup_failure_keeps_both_and_reports_paths(tmp_path, monkeypatch):
    first = writer.upsert_note(_payload(), str(tmp_path), "Books")
    source = Path(first["note_path"])
    before = source.read_bytes()
    original = Path.unlink
    def fail_source(path, *args, **kwargs):
        if path == source:
            raise PermissionError("injected source cleanup failure")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", fail_source)
    result = writer.upsert_note(_payload("Renamed"), str(tmp_path), "Books")
    assert not result["ok"] and result["published"]
    assert result["cleanup_pending"] == [str(source)]
    assert source.read_bytes() == before
    assert Path(result["note_path"]).exists()
    assert list(tmp_path.rglob("*.tmp")) == []


def test_move_evicts_cache(tmp_path):
    first = writer.upsert_note(_payload(), str(tmp_path), "Books")
    source = Path(first["note_path"])
    writer._read_note_cached(source)
    writer._note_profile(source)
    result = writer.upsert_note(_payload("Renamed"), str(tmp_path), "Books")
    assert result["ok"] and result["moved"] and not source.exists()
    assert str(source) not in writer._TEXT_CACHE
    assert str(source) not in writer._PROFILE_CACHE


@pytest.mark.parametrize("mode", ["target", "directory", "traversal"])
def test_symlinks_and_traversal_do_not_escape(tmp_path, mode):
    vault = tmp_path / "vault"
    vault.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    note = outside / "untouched.md"
    note.write_text("private")
    if mode == "target":
        (vault / "link.md").symlink_to(note)
        result = writer.upsert_note(_payload(), str(vault), "Books", str(vault / "link.md"))
    else:
        (vault / "Books").symlink_to(outside, target_is_directory=True)
        directory = "Books" if mode == "directory" else "../outside"
        result = writer.upsert_note(_payload(), str(vault), directory)
    assert not result["ok"] and "escapes vault" in result["error"]
    assert note.read_text() == "private"
    assert list(outside.iterdir()) == [note]


@pytest.mark.parametrize("content", [
    "---\ntitle: Old\n---\n## Summary\nOld.\n## User Notes\nFirst.\n## User Notes\nSecond.\n",
    "Prefix user text.\n" + writer.BEGIN_MARKER + "\n## User Notes\nGenerated.\n" + writer.END_MARKER + "\nSuffix user text.\n",
    "Handwritten without a boundary.\n",
])
def test_old_boundaries_retain_user_text_and_become_idempotent(tmp_path, content):
    note = tmp_path / "old.md"
    note.write_text(content)
    first = writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))
    after = note.read_text()
    second = writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))
    assert first["ok"] and second["ok"] and not second["updated"]
    if "Prefix" in content:
        assert "Prefix user text." in after and "Suffix user text." in after
    elif "First." in content:
        assert "First.\n## User Notes\nSecond." in after
    else:
        assert content in after


def test_non_isbn_authors_editions_and_ambiguity(tmp_path):
    payload = _payload()
    payload.pop("isbn13")
    first = writer.upsert_note(payload, str(tmp_path), "Books")
    payload["metadata"]["authors"] = ["Different Author"]
    second = writer.upsert_note(payload, str(tmp_path), "Books")
    payload["metadata"]["publisher"] = "Different Edition"
    third = writer.upsert_note(payload, str(tmp_path), "Books")
    assert len({r["note_path"] for r in (first, second, third)}) == 3
    source = Path(third["note_path"])
    source.with_name("duplicate.md").write_bytes(source.read_bytes())
    result = writer.upsert_note(payload, str(tmp_path), "Books")
    assert not result["ok"] and "ambiguous identity" in result["error"]
    payload["metadata"]["authors"] = []
    result = writer.upsert_note(payload, str(tmp_path), "Books")
    assert not result["ok"]


def test_real_resolver_to_writer_stdin_and_dashboard(tmp_path):
    import subprocess
    import sys
    import metadata_resolver
    import resolve_metadata
    from metadata_cache import MetadataCache
    class Response:
        status_code = 200
        def json(self):
            return {"items": [
                {"volumeInfo": {"title": "Wrong", "authors": ["Other"]}},
                {"volumeInfo": {"title": "Synthetic Book", "authors": ["Synthetic Author"],
                                "description": "Description", "infoLink": "https://books.google.com/books?id=Synthetic"}},
            ]}
    calls = []
    def get(*args, **kwargs):
        calls.append(kwargs)
        return Response()
    cache = MetadataCache(tmp_path / "cache.sqlite3")
    assert cache.persistent
    resolver = metadata_resolver.MetadataResolver(providers=["google_books"],
        cache=cache, request_get=get,
        google_min_interval_ms=0)
    resolved = resolve_metadata.resolve_book_metadata(title="Synthetic Book", author="Synthetic Author", resolver=resolver)
    assert resolved["ok"] and resolved["isbn13"] is None
    assert calls[0]["params"]["maxResults"] == 5
    command = [sys.executable, str(writer.SCRIPT_DIR / "upsert_obsidian_note.py"),
               "--metadata-json", "-", "--vault-path", str(tmp_path)]
    first = subprocess.run(command, input=json.dumps(resolved), text=True, capture_output=True)
    assert first.returncode == 0, first.stderr
    result = json.loads(first.stdout)
    second = subprocess.run(command, input=json.dumps(resolved), text=True, capture_output=True)
    assert second.returncode == 0 and not json.loads(second.stdout)["updated"]
    dashboard = subprocess.run([sys.executable, str(writer.SCRIPT_DIR / "generate_dashboard.py"),
                               "--vault-path", str(tmp_path)], text=True, capture_output=True)
    assert dashboard.returncode == 0
    assert json.loads(dashboard.stdout)["counts"]["total_books"] == 1
    assert Path(result["note_path"]).exists()


def test_migration_preview_uses_writer_and_no_writes(tmp_path):
    import migrate_goodreads_csv as migration
    csv = tmp_path / "books.csv"
    csv.write_text("Title,Author,Book Id\nValid,Author,\nInvalid,,\nLegacy,,123\n")
    result = migration.migrate_csv(str(csv), str(tmp_path), "Books", group_by_shelf=True)
    assert result["ok"] and result["stats"]["skipped"] == 1
    assert result["preview"]["would_create"] == 2
    assert list(tmp_path.iterdir()) == [csv]
    live = migration.migrate_csv(str(csv), str(tmp_path), "Books", dry_run=False, enrich=False, group_by_shelf=True)
    assert live["stats"]["created"] == 2 and live["stats"]["skipped"] == 1


def test_dashboard_fault_and_encoding_errors(tmp_path, monkeypatch):
    import common_atomic
    import generate_dashboard as dashboard
    import migrate_goodreads_csv as migration
    (tmp_path / "Books").mkdir()
    note = tmp_path / "Dashboard.md"
    note.write_text("Original dashboard")
    def fail(*args):
        raise OSError("injected replace failure")
    monkeypatch.setattr(common_atomic.os, "replace", fail)
    result = dashboard.generate_dashboard(str(tmp_path), "Books", "Dashboard.md", str(dashboard.DEFAULT_TEMPLATE))
    assert not result["ok"] and note.read_text() == "Original dashboard"
    (tmp_path / "Books" / "bad.md").write_bytes(b"\xff")
    assert not dashboard.generate_dashboard(str(tmp_path), "Books", "Dashboard.md", str(dashboard.DEFAULT_TEMPLATE))["ok"]
    csv = tmp_path / "bad.csv"
    csv.write_bytes(b"\xff")
    assert not migration.migrate_csv(str(csv), str(tmp_path), "Books")["ok"]
    assert list(tmp_path.rglob("*.tmp")) == []


def test_destination_created_during_publication_is_not_clobbered(tmp_path, monkeypatch):
    import common_atomic
    first = writer.upsert_note(_payload(), str(tmp_path), "Books")
    source = Path(first["note_path"])
    before = source.read_bytes()
    link = common_atomic.os.link
    def race(temp, target):
        target.write_text("Concurrent destination")
        return link(temp, target)
    monkeypatch.setattr(common_atomic.os, "link", race)
    result = writer.upsert_note(_payload("Renamed"), str(tmp_path), "Books")
    assert not result["ok"] and not result["published"]
    assert source.read_bytes() == before
    assert Path(result["note_path"]).read_text() == "Concurrent destination"
    assert list(tmp_path.rglob("*.tmp")) == []


def test_archive_excludes_developer_artifacts(tmp_path):
    import shutil
    import subprocess
    import tarfile
    repo = Path(__file__).resolve().parents[3]
    package = repo / "scripts" / "package_skill_local.sh"
    if not package.exists():
        pytest.skip("repository packaging helper not installed")
    isolated = tmp_path / "package"
    (isolated / "scripts").mkdir(parents=True)
    shutil.copyfile(package, isolated / "scripts" / package.name)
    skill = isolated / "skill" / "book-capture-obsidian"
    shutil.copytree(repo / "skill" / "book-capture-obsidian", skill)
    for folder in (".venv", "venv", ".pytest_cache", ".mypy_cache", "__pycache__", "tests"):
        (skill / folder).mkdir(exist_ok=True)
        (skill / folder / "synthetic.txt").write_text("excluded")
    (skill / "requirements-dev.txt").write_text("excluded")
    run = subprocess.run(["sh", str(isolated / "scripts" / package.name)], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    with tarfile.open(next((isolated / "dist").glob("*.tgz"))) as archive:
        names = archive.getnames()
    assert "book-capture-obsidian/scripts/common_atomic.py" in names
    assert "book-capture-obsidian/assets/templates/library-dashboard-template.md" in names
    assert not any(set(Path(n).parts) & {".venv", "venv", ".pytest_cache", ".mypy_cache", "__pycache__", "tests", "requirements-dev.txt"} for n in names)


def test_legacy_adapters_and_provider_only_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOK_CAPTURE_VAULT_PATH", str(tmp_path))
    note = tmp_path / "legacy.md"
    first = writer.upsert_note(note, _payload())
    assert first["ok"]
    assert not writer.upsert_note(_payload(), note)["updated"]
    assert not writer.upsert_note(note_path=note, book=_payload())["updated"]
    payload = _payload()
    payload.pop("isbn13")
    payload["metadata"]["authors"] = []
    payload["metadata"]["source_url"] = "https://openlibrary.org/works/OL123W"
    first = writer.upsert_note(payload, str(tmp_path), "Books")
    assert first["ok"]
    assert not writer.upsert_note(payload, str(tmp_path), "Books")["updated"]


def test_shelf_refile_failure_and_collision_preserve_source(tmp_path, monkeypatch):
    import common_atomic
    first = writer.upsert_note(_payload(), str(tmp_path), "Books")
    source = Path(first["note_path"])
    before = source.read_bytes()
    target_dir = tmp_path / "Books" / "read"
    target_dir.mkdir()
    target = target_dir / source.name
    target.write_text("Different note")
    result = writer.upsert_note(_payload(), str(tmp_path), "Books", refile_dir=str(target_dir))
    assert not result["ok"] and source.read_bytes() == before
    target.unlink()
    def fail(*args):
        raise OSError("injected refile failure")
    monkeypatch.setattr(common_atomic.os, "link", fail)
    result = writer.upsert_note(_payload(), str(tmp_path), "Books", refile_dir=str(target_dir))
    assert not result["ok"] and source.read_bytes() == before and not target.exists()


def test_user_crlf_and_blank_lines_remain_exact(tmp_path):
    note = tmp_path / "old.md"
    user = "## User Notes\r\n\r\n  Indented.\r\n## User Notes\r\nSecond.\r\n\r\n"
    note.write_bytes(("---\r\ntitle: Old\r\n---\r\n## Summary\r\nOld.\r\n" + user).encode())
    assert writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))["ok"]
    assert note.read_bytes().endswith(user.encode())
    assert not writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))["updated"]


def test_malicious_marker_and_headings_are_inert(tmp_path):
    payload = _payload("Title\n## User Notes")
    payload["metadata"]["description"] = "Intro.\n## User Notes\n" + writer.USER_MARKER + "\nExternal."
    first = writer.upsert_note(payload, str(tmp_path), "Books")
    note = Path(first["note_path"])
    content = note.read_text()
    assert content.count(writer.USER_MARKER) == 1
    assert content.count("\n## User Notes\n") == 1
    assert "\\## User Notes" in content
    assert not writer.upsert_note(payload, str(tmp_path), "Books")["updated"]


def test_public_cli_encoding_errors_are_json(tmp_path):
    import subprocess
    import sys
    (tmp_path / "Books").mkdir()
    (tmp_path / "Books" / "bad.md").write_bytes(b"\xff")
    csv = tmp_path / "bad.csv"
    csv.write_bytes(b"\xff")
    for script, extra in [("generate_dashboard.py", []),
                          ("migrate_goodreads_csv.py", ["--csv", str(csv), "--dry-run"])]:
        run = subprocess.run([sys.executable, str(writer.SCRIPT_DIR / script), "--vault-path", str(tmp_path)] + extra,
                             capture_output=True, text=True)
        assert run.returncode == 1 and not json.loads(run.stdout)["ok"]
        assert "Traceback" not in run.stderr


def test_partial_write_and_temp_cleanup_failures(tmp_path, monkeypatch):
    import common_atomic
    first = writer.upsert_note(_payload(), str(tmp_path), "Books")
    source = Path(first["note_path"])
    before = source.read_bytes()
    fdopen = common_atomic.os.fdopen
    class PartialWriter:
        def __init__(self, handle):
            self.handle = handle
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.handle.close()
        def write(self, text):
            self.handle.write(text[:10])
            raise OSError("injected partial write")
    monkeypatch.setattr(common_atomic.os, "fdopen", lambda *a, **k: PartialWriter(fdopen(*a, **k)))
    payload = _payload("Renamed")
    result = writer.upsert_note(payload, str(tmp_path), "Books")
    assert not result["ok"] and source.read_bytes() == before
    assert list(tmp_path.rglob("*.tmp")) == []
    unlink = Path.unlink
    def fail_temp(path, *args, **kwargs):
        if path.suffix == ".tmp":
            raise PermissionError("injected temp cleanup failure")
        return unlink(path, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", fail_temp)
    result = writer.upsert_note(payload, str(tmp_path), "Books")
    assert not result["ok"] and result["cleanup_pending"]
    assert source.read_bytes() == before
    for temp in tmp_path.rglob("*.tmp"):
        unlink(temp)


def test_goodreads_cli_preview_import_and_rerun(tmp_path):
    import subprocess
    import sys
    csv = tmp_path / "books.csv"
    csv.write_text("Title,Author,Book Id,Exclusive Shelf\nSynthetic,Author,123,read\n")
    command = [sys.executable, str(writer.SCRIPT_DIR / "migrate_goodreads_csv.py"),
               "--csv", str(csv), "--vault-path", str(tmp_path), "--group-by-shelf", "--no-enrich"]
    preview = subprocess.run(command + ["--dry-run"], text=True, capture_output=True)
    assert preview.returncode == 0 and json.loads(preview.stdout)["preview"]["would_create"] == 1
    assert not (tmp_path / "Books").exists()
    first = subprocess.run(command, text=True, capture_output=True)
    assert first.returncode == 0 and json.loads(first.stdout)["stats"]["created"] == 1
    second = subprocess.run(command, text=True, capture_output=True)
    assert second.returncode == 0 and json.loads(second.stdout)["stats"]["unchanged"] == 1
    assert len(list((tmp_path / "Books" / "read").glob("*.md"))) == 1



def test_legacy_marker_in_user_text_is_preserved(tmp_path):
    first = writer.upsert_note(_payload(), str(tmp_path), "Books")
    note = Path(first["note_path"])
    user = "Personal before.\n" + writer.BEGIN_MARKER + "\nPersonal inside.\n" + writer.END_MARKER + "\nPersonal after.\n"
    note.write_text(note.read_text() + user)
    assert writer.upsert_note(_payload(), str(tmp_path), "Books")["ok"]
    assert note.read_text().endswith(user)
    assert not writer.upsert_note(_payload(), str(tmp_path), "Books")["updated"]


def test_isbn_identity_precedes_goodreads_and_target_guards(tmp_path):
    payload = _payload()
    first = writer.upsert_note(payload, str(tmp_path), "Books")
    legacy = {"goodreads_book_id": "123", "metadata": {"title": "Legacy"}}
    assert writer.upsert_note(legacy, str(tmp_path), "Books")["ok"]
    payload["goodreads_book_id"] = "123"
    result = writer.upsert_note(payload, str(tmp_path), "Books")
    assert result["ok"] and result["note_path"] == first["note_path"]
    payload.pop("isbn13")
    payload.pop("goodreads_book_id")
    result = writer.upsert_note(payload, str(tmp_path), "Books", first["note_path"])
    assert not result["ok"] and "incompatible identity" in result["error"]


@pytest.mark.parametrize("frontmatter", [
    b'isbn_13: "9780141439518"\nisbn_10: "0140449116"\n',  # hand-edited mismatch
    b'title: Caf\xe9\n',                                    # not UTF-8
    b'isbn_13: "97803064\n',                                 # unterminated quote
    b"goodreads_book_id: '123\n",                           # unterminated quote
    b'isbn_13: "9780141439518" extra\n',                   # unsupported suffix
])
def test_unrelated_malformed_note_does_not_block_captures(tmp_path, frontmatter):
    odd = tmp_path / "Books" / "odd.md"
    odd.parent.mkdir(parents=True)
    original = b"---\n" + frontmatter + b"---\n## User Notes\nmine\n"
    odd.write_bytes(original)
    result = writer.upsert_note(_payload(), str(tmp_path), "Books")
    assert result["ok"], result
    assert Path(result["note_path"]) != odd
    assert odd.read_bytes() == original
    if b"\xe9" not in frontmatter:
        assert any("odd.md" in warning for warning in result["warnings"])


def test_malformed_note_mentioning_requested_isbn_still_fails(tmp_path):
    payload = _payload()
    isbn = writer._prepare_metadata(payload)[0]
    odd = tmp_path / "Books" / "odd.md"
    odd.parent.mkdir(parents=True)
    # Hyphenated ISBN-13 plus a conflicting ISBN-10: this note may be the match.
    hyphenated = f"{isbn[:3]}-{isbn[3:]}"
    odd.write_text(f'---\nisbn_13: "{hyphenated}"\nisbn_10: "0140449116"\n---\n', encoding="utf-8")
    result = writer.upsert_note(payload, str(tmp_path), "Books")
    assert not result["ok"] and "conflicting ISBN" in result["error"]
    assert list((tmp_path / "Books").glob("*.md")) == [odd]


def test_short_goodreads_id_is_matched_as_whole_token(tmp_path):
    import migrate_goodreads_csv as migration
    books = tmp_path / "Books"
    books.mkdir()
    (books / "odd.md").write_text('---\nisbn_13: "97803064\nyear: 2021\n---\n', encoding="utf-8")
    csv = tmp_path / "books.csv"
    csv.write_text("Book Id,Title,Author,ISBN13,Exclusive Shelf\n1,Emma,Jane Austen,,read\n", encoding="utf-8")
    result = migration.migrate_csv(str(csv), str(tmp_path), "Books", dry_run=True)
    assert result["ok"] and result["stats"]["skipped"] == 0, result
    assert result["preview"]["would_create"] == 1


@pytest.mark.parametrize("code", ["EPERM", "EOPNOTSUPP"])
def test_filesystem_without_hard_links_still_creates_and_moves(tmp_path, monkeypatch, code):
    import errno
    import os
    def no_links(*args, **kwargs):
        raise OSError(getattr(errno, code), "hard links not supported")
    monkeypatch.setattr(os, "link", no_links)
    first = writer.upsert_note(_payload(), str(tmp_path), "Books")
    assert first["ok"] and first["created"], first
    note = Path(first["note_path"])
    note.write_text(note.read_text() + "\nPersonal.\n", encoding="utf-8")
    moved = writer.upsert_note(_payload("Renamed"), str(tmp_path), "Books")
    assert moved["ok"] and moved["moved"], moved
    assert not note.exists() and "Personal." in Path(moved["note_path"]).read_text()
    assert not list(tmp_path.rglob(".book-capture-*.tmp"))


def test_fallback_never_clobbers_existing_destination(tmp_path, monkeypatch):
    import errno
    import os
    import common_atomic
    monkeypatch.setattr(os, "link", lambda *a, **k: (_ for _ in ()).throw(OSError(errno.EPERM, "no links")))
    target = tmp_path / "note.md"
    target.write_text("someone else's note", encoding="utf-8")
    with pytest.raises(common_atomic.PublicationError) as raised:
        common_atomic.publish_text(target, "new content")
    assert not raised.value.published
    assert target.read_text() == "someone else's note"
    assert not list(tmp_path.glob(".book-capture-*.tmp"))


def test_real_link_failure_is_not_masked_by_fallback(tmp_path, monkeypatch):
    import errno
    import os
    import common_atomic
    monkeypatch.setattr(os, "link", lambda *a, **k: (_ for _ in ()).throw(OSError(errno.ENOSPC, "disk full")))
    with pytest.raises(common_atomic.PublicationError):
        common_atomic.publish_text(tmp_path / "new.md", "content")
    assert not (tmp_path / "new.md").exists()
