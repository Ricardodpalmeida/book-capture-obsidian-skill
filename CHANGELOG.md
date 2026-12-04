# Changelog

## 1.5.0 (2026-12-04)

- Skip unrelated notes with unreadable identity fields (with a warning) instead of failing every capture; stay strict when such a note mentions the requested identity.
- Publish new notes on filesystems without hard links through an exclusive reservation instead of failing.
- Keep Python 3.10 core installs dependency-safe; photo dependencies remain pinned to Pillow 13 on Python 3.11+, with explicit errors instead of a vulnerable downgrade.

- Publish notes and dashboards through sibling temporary files; refuse move collisions and report retained-source cleanup failures.
- Support conservative non-ISBN captures and stdin metadata; preserve old and explicit user-note boundaries.
- Validate Goodreads previews with the writer, isolate test settings, and exclude development files from archives.
- Select matching Google title candidates, cache stable misses, and pin CI Actions with read-only permissions.
- Preserve old user marker examples/outer text, sync new destination ancestry before move cleanup, retain compatible strong identities, and reject known invalid preview ancestors.

## 1.4.6 (2026-12-01)

- Documentation only: Make the Goodreads dry-run entry point easier to find in the packaged README. Agent instructions, code, operational references, tests, templates, dependencies and configuration are unchanged.

## 1.4.4 (2026-11-16)

- Documentation only: Make the packaged README self-contained with a short overview and a direct link to its canonical ClawHub page. Agent instructions, code, operational references, examples, templates, dependencies and configuration are unchanged.

## 1.4.2 (2026-11-15)

- Documentation only: add README quick-navigation links. Add a human-facing documentation index to the Book Capture package. Agent instructions, scripts, references, examples, dependencies and configuration are unchanged.

## 1.4.1

- Report block filled from the scripts' JSON (created, updated, skipped, note paths, providers, warnings); slashes in prose replaced by words. From the 1 November 2026 skills audit. No script changes.

## 1.4.0

- Make Google-only, Open-Library-only and both provider orders explicit across workflows.
- Add configurable Google request pacing; defer quota-related 403 and respect long/numeric/date Retry-After across runs.
- Document project API-key setup, actual quotas and conditional increase requests without promising extra capacity from billing.
- Remove repeated instructions while preserving note contracts, data protections and recovery guidance.

## 1.3.6

- Condense instructions while preserving workflows, data contracts and user-note protection.
- Count Google retry attempts against the request budget; use a one-second Open Library interval by default.
- Fix Windows wiki-link separators and note line endings. Correct cache, quota and cover-privacy claims; document Windows setup.

## 1.3.5

- Licensed under MIT-0 (MIT No Attribution), declared in the SKILL.md frontmatter and a LICENSE file. No code changes.

## 1.3.4

- Security: shelf names in the dashboard's shelf table are escaped like note text, so a crafted shelf name can no longer run Dataview JS. Pipes are escaped too, so they no longer break the table.

## 1.3.3

- Security: backslashes in external text are escaped too, so a backslash placed before a backtick can no longer switch the 1.3.2 escaping back off.

## 1.3.2

- Security: titles and summaries from external sources can no longer inject code blocks or Dataview JS queries into book notes. Backticks and tildes in that text are escaped. Existing notes are rewritten safely on the next run.

## 1.3.1

- Sharper description and README, plus links to the author's other skills and site. No code changes.

## 1.3.0 (unreleased)

- Quota-aware metadata: Open Library first, Google Books only for missing fields, SQLite cache, per-run Google budget and a persisted cooldown after HTTP 429. Goodreads dry runs make no network calls; `--limit` for small batches.
- Open Library ISBN lookups now return a description: the `jscmd=data` response has no work link, so the resolver follows the edition record to the work. Before this, almost every ISBN fell through to Google Books for the description, which is what exhausted the free quota.
- Title searches (Open Library and Google Books) only accept a result whose title and author match the query, and never adopt an edition ISBN. Checked against live Open Library data, where "The Three-Body Problem" by Liu Cixin otherwise resolves to its sequel or to an unrelated physics book.
- When an ISBN has no Open Library record (common for Portuguese and other non-English editions), the resolver tries the Open Library title and author search before Google. Work-level search results no longer set a publisher, because the list belongs to other editions.
- Descriptions with Windows line endings no longer make every re-run rewrite the note.
- Goodreads rows without an ISBN are imported (previously all skipped) and matched on re-runs by `goodreads_book_id`.
- Dashboard counts by `shelf`, uses the configured notes folder, finds its template from any working directory, and cannot write outside the vault.
- Scripts refuse to write without an existing vault directory.
- `--group-by-shelf` keeps notes inside the vault and never deletes a note on a name collision.
- Related-note folders and note language (`en`/`pt`) are configurable; no vault-specific folder names.
- Bulk imports cache parsed notes (600 rows: 16 s to 2.6 s).
- SKILL.md rewritten with OpenClaw requirements metadata, network disclosure and `setup.sh`; dependencies pinned and audited; developer scripts no longer shipped inside the skill.

## 1.2.1

- Photo import: semantic tags, related links, `Title - Author (Publisher, Year)` filenames, simplified frontmatter.
