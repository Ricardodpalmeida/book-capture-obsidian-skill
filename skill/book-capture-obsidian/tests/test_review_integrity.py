"""Independent-review regressions; synthetic files and transport only."""
from pathlib import Path

import pytest
import common_atomic as atomic
import upsert_obsidian_note as writer
from test_upsert import _payload


@pytest.mark.parametrize("marker", ["legacy", "new", "outer"])
def test_old_user_marker_examples_and_external_frontmatter(tmp_path, marker):
    user = "## User Notes\r\nBefore\r\nKEEP PERSONAL\r\n"
    user += (writer.BEGIN_MARKER + "\r\nInside\r\n" + writer.END_MARKER if marker == "legacy" else writer.USER_MARKER) + "\r\nAfter\r\n## User Notes\r\nRepeated\r\n"
    old = "---\r\ncustom: PERSONAL-FM\r\n---\r\n## Summary\r\nGenerated\r\n" + user
    if marker == "outer":
        old = "---\r\ncustom: PERSONAL-FM\r\n---\r\nPrefix\r\n" + writer.BEGIN_MARKER + "\r\nGenerated\r\n" + writer.END_MARKER + "\r\n" + user
    note = tmp_path / "old.md"
    note.write_bytes(old.encode())
    result = writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))
    assert result["ok"], result
    assert note.read_bytes().endswith(user.encode())
    if marker == "outer":
        assert b"custom: PERSONAL-FM" in note.read_bytes()
    assert not writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))["updated"]


@pytest.mark.parametrize("fail_at", [None, "nested", "new", "."])
def test_new_ancestry_synced_before_source_unlink(tmp_path, monkeypatch, fail_at):
    source = tmp_path / "source.md"
    source.write_text("original")
    target = tmp_path / "new" / "nested" / "destination.md"
    events = []
    sync, unlink = atomic._sync_directory, Path.unlink
    def recorded_sync(path):
        name = path.relative_to(tmp_path).as_posix()
        events.append("sync:" + name)
        if name == fail_at or (fail_at == "nested" and name == "new/nested"):
            raise OSError("injected ancestor sync failure")
        sync(path)
    def recorded_unlink(path, *args, **kwargs):
        events.append("unlink:" + path.relative_to(tmp_path).as_posix())
        return unlink(path, *args, **kwargs)
    monkeypatch.setattr(atomic, "_sync_directory", recorded_sync)
    monkeypatch.setattr(Path, "unlink", recorded_unlink)
    if fail_at is None:
        atomic.publish_text(target, "replacement", source=source)
        removal = events.index("unlink:source.md")
        assert events.index("sync:new/nested") < events.index("sync:new") < events.index("sync:.") < removal
    else:
        with pytest.raises(atomic.PublicationError) as caught:
            atomic.publish_text(target, "replacement", source=source)
        assert source.read_text() == "original"
        assert "unlink:source.md" not in events
        assert caught.value.published
        assert str(source) in caught.value.cleanup_pending
    assert not list(tmp_path.rglob("*.tmp"))


@pytest.mark.parametrize("existing,incoming", [
    ('isbn_13: "9780306406157"', {"goodreads_book_id": "456"}),
    ('goodreads_book_id: "123"', {"goodreads_book_id": "456"}),
    ('isbn_10: "0306406152"', {}),
    ('isbn_13: "9780306406157"\ngoodreads_book_id: "123"', {"isbn13": "9780306406157", "goodreads_book_id": "456"}),
])
def test_explicit_identity_conflicts_do_not_write(tmp_path, existing, incoming):
    note = tmp_path / "note.md"
    note.write_text("---\n" + existing + "\n---\n## User Notes\nPersonal\n")
    before = note.read_bytes()
    payload = _payload()
    payload.pop("isbn13")
    payload.update(incoming)
    result = writer.upsert_note(payload, str(tmp_path), "Books", str(note))
    assert not result["ok"] and "identity" in result["error"]
    assert note.read_bytes() == before


@pytest.mark.parametrize("explicit", [True, False])
def test_compatible_goodreads_retains_both_isbn_forms(tmp_path, explicit):
    books = tmp_path / "Books"
    books.mkdir()
    note = books / "old.md"
    note.write_text('---\nisbn_10: "0306406152"\ngoodreads_book_id: "123"\n---\n## User Notes\nPersonal\n')
    payload = _payload()
    payload.pop("isbn13")
    payload["goodreads_book_id"] = "123"
    result = writer.upsert_note(payload, str(tmp_path), "Books", str(note) if explicit else None)
    assert result["ok"], result
    text = Path(result["note_path"]).read_text()
    assert 'isbn_13: "9780306406157"' in text and 'isbn_10: "0306406152"' in text
    assert 'goodreads_book_id: "123"' in text
    # Equivalent ISBN-13 input retains the compatible Goodreads ID too.
    result = writer.upsert_note(_payload(), str(tmp_path), "Books", result["note_path"] if explicit else None)
    assert result["ok"] and 'goodreads_book_id: "123"' in Path(result["note_path"]).read_text()


@pytest.mark.parametrize("scalar", ["~", "Null", "NULL", "null # absent", '"9780306406157" # edition', "'9780306406157' # edition", '978-0-306-40615-7 # edition'])
def test_valid_identity_scalars(tmp_path, scalar):
    note = tmp_path / "old.md"
    note.write_text("---\nisbn_13: " + scalar + "\n---\n## User Notes\nPersonal\n")
    result = writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))
    assert result["ok"], result


def test_known_file_ancestor_rejected_in_preview_and_live(tmp_path):
    import migrate_goodreads_csv as migration
    (tmp_path / "Books").mkdir()
    (tmp_path / "Books" / "read").write_text("not a directory")
    csv = tmp_path / "books.csv"
    csv.write_text("Title,Author,Book Id,Exclusive Shelf\nSynthetic,Author,123,read\n")
    for dry in (True, False):
        result = migration.migrate_csv(str(csv), str(tmp_path), "Books", dry_run=dry, group_by_shelf=True, enrich=False)
        assert result["stats"]["skipped"] == 1 and "directory" in result["errors"][0]["error"]
        if dry:
            assert result["preview"]["would_create"] == 0
    assert sorted(p.name for p in (tmp_path / "Books").iterdir()) == ["read"]


@pytest.mark.parametrize("items", [[], [{"volumeInfo": {"title": "Unrelated"}}]])
def test_stable_negative_title_cache_is_persistent(tmp_path, items):
    from metadata_cache import MetadataCache
    from metadata_resolver import MetadataResolver
    cache_path = tmp_path / "cache.sqlite3"
    cache = MetadataCache(cache_path)
    assert cache.persistent
    calls = []
    class Response:
        status_code = 200
        def json(self):
            return {"items": items}
    def get(*args, **kwargs):
        calls.append(1)
        return Response()
    def resolver(cache):
        return MetadataResolver(providers=["google_books"], cache=cache, request_get=get, google_min_interval_ms=0)
    resolver(cache).lookup(title="Synthetic", author="Author")
    resolver(MetadataCache(cache_path)).lookup(title="Synthetic", author="Author")
    assert len(calls) == 1


@pytest.mark.parametrize("explicit", [True, False])
@pytest.mark.parametrize("known,incoming", [
    ('isbn_13: "9780306406157"\ngoodreads_book_id: "123"', {"isbn13": "9780140328721", "goodreads_book_id": "123"}),
    ('isbn_10: "0306406152"\ngoodreads_book_id: "123"', {"isbn13": "9780306406157", "goodreads_book_id": "456"}),
])
def test_shared_identity_conflicts_reject_both_paths(tmp_path, explicit, known, incoming):
    books = tmp_path / "Books"
    books.mkdir()
    note = books / "old.md"
    note.write_text("---\n" + known + "\n---\n## User Notes\nPersonal\n")
    before = note.read_bytes()
    payload = _payload()
    payload.update(incoming)
    result = writer.upsert_note(payload, str(tmp_path), "Books", str(note) if explicit else None)
    assert not result["ok"] and "identity" in result["error"]
    assert note.read_bytes() == before and list(books.iterdir()) == [note]


@pytest.mark.parametrize("explicit", [True, False])
def test_compatible_goodreads_identity_can_gain_isbn(tmp_path, explicit):
    payload = _payload()
    payload.pop("isbn13")
    payload["goodreads_book_id"] = "123"
    first = writer.upsert_note(payload, str(tmp_path), "Books")
    payload["isbn13"] = "9780306406157"
    result = writer.upsert_note(payload, str(tmp_path), "Books", first["note_path"] if explicit else None)
    assert result["ok"], result
    content = Path(result["note_path"]).read_text()
    assert 'isbn_13: "9780306406157"' in content and 'goodreads_book_id: "123"' in content
    assert not writer.upsert_note(payload, str(tmp_path), "Books", result["note_path"] if explicit else None)["updated"]


def test_unrelated_commented_identity_does_not_block_capture(tmp_path):
    books = tmp_path / "Books"
    books.mkdir()
    old = books / "other.md"
    old.write_text('---\nisbn_13: "9780306406157" # edition\n---\n## User Notes\nPersonal\n')
    before = old.read_bytes()
    payload = _payload()
    payload.pop("isbn13")
    result = writer.upsert_note(payload, str(tmp_path), "Books")
    assert result["ok"] and result["note_path"] != str(old)
    assert old.read_bytes() == before


def test_ancestor_sync_retry_still_retains_source_on_failure(tmp_path, monkeypatch):
    source = tmp_path / "source.md"
    source.write_text("original")
    # The directories may remain after a failed previous attempt.
    parent = tmp_path / "new" / "nested"
    parent.mkdir(parents=True)
    target = parent / "destination.md"
    original_sync = atomic._sync_directory
    def fail_new(path):
        if path == tmp_path / "new":
            raise OSError("retry ancestor sync failure")
        original_sync(path)
    monkeypatch.setattr(atomic, "_sync_directory", fail_new)
    with pytest.raises(atomic.PublicationError) as caught:
        atomic.publish_text(target, "replacement", source=source)
    assert caught.value.published and source.read_text() == "original"
    assert str(source) in caught.value.cleanup_pending


def test_ambiguous_marker_span_over_old_user_heading_keeps_whole_text(tmp_path):
    note = tmp_path / "old.md"
    old = "---\ncustom: personal\n---\nSummary mentioning " + writer.BEGIN_MARKER + "\n## User Notes\nKEEP PERSONAL\n" + writer.END_MARKER + "\nAfter\n"
    note.write_text(old)
    assert writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))["ok"]
    assert old in note.read_text()
    assert not writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))["updated"]


@pytest.mark.parametrize("suffix", [
    "KEEP PERSONAL\n" + writer.END_MARKER + "\nAfter\n",
    "## My Notes\nKEEP PERSONAL\n" + writer.END_MARKER + "\nAfter\n",
    "KEEP PERSONAL\n" + writer.END_MARKER + "\n## User Notes\nAfter\n",
], ids=["no-heading", "renamed-heading", "later-old-heading"])
def test_ambiguous_explicit_boundary_span_retains_whole_note(tmp_path, suffix):
    note = tmp_path / "old.md"
    old = "---\ntitle: Old\n---\nSummary example " + writer.BEGIN_MARKER + "\n" + writer.USER_MARKER + "\n" + suffix
    note.write_text(old)
    result = writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))
    assert result["ok"], result
    assert old in note.read_text()
    before = note.read_bytes()
    for _ in range(2):
        repeated = writer.upsert_note(_payload(), str(tmp_path), "Books", str(note))
        assert repeated["ok"] and not repeated["updated"]
        assert note.read_bytes() == before
