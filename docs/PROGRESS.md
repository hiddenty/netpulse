# netpulse progress log

The project's running record: where things stand, and every change in plain
language, with timestamps. Newest entry first.

- `git log`: what was committed.
- `docs/journal/`: Femi's own learning notes.
- **This file**: what was done, why, and whether it was verified, committed or not.

Timestamps are local time with UTC offset (WAT = UTC+01:00).

---

## Status

| Phase | Scope | State |
|-------|-------|-------|
| 0 | Scaffolding: folders, .gitignore, .env.example, README, Makefile, LICENSE | ✅ Done (not yet committed) |
| 1 | Containerlab lab: SR Linux topology and startup configs | ⏳ Next |
| 2+ | Telegraf, Prometheus, Alertmanager, Grafana, sysmon, chaos, analysis | ⬜ Not started |

**Next step:** Femi checks host prerequisites (Docker, Containerlab, git, RAM,
CPU) in WSL. Move the repo into the WSL filesystem before Phase 1.

**Open items**
- `docs/journal/` is empty, so git will not track it. Femi adds a `.gitkeep`
  or a first entry (Claude does not write in that folder).
- CLAUDE.md shows rich-text paste artifacts (`\#`, `&#x20;`, doubled blank
  lines). On GitHub the `\#` lines render as plain text, not headings.

---

## Log

### 2026-12-05 12:16 +01:00: Phase 0 skeleton audited, line endings fixed, progress log added

**What**
- Audited the existing skeleton against the Phase 0 spec. All 13 folders,
  `.gitignore`, `.env.example`, `README.md` (9 headings), `Makefile`
  (`up`/`down`/`status`/`check`, all stubs) and MIT `LICENSE` (Shalom
  Femi-Apata) were already present, created 2026-12-05 ~04:20.
- Converted all root text files from CRLF to LF line endings.
- `.gitignore`: added `.mypy_cache/`, `.ruff_cache/`, `*:Zone.Identifier`.
- Created this file (`docs/PROGRESS.md`).
- CLAUDE.md: added an engineering rule to update this log at the end of every step.

**Why**
- `.gitattributes` says LF, but the files on disk were CRLF (git reported
  `w/crlf` for CLAUDE.md). CRLF breaks Makefiles, shell scripts and configs
  read by Linux containers. Fixing it now keeps the problem out of later phases.
- A readable log makes progress easy to follow between sessions without
  reading diffs.

**Files changed**
`.env.example`, `.gitattributes`, `.gitignore`, `LICENSE`, `Makefile`,
`README.md`, `CLAUDE.md`, `docs/PROGRESS.md` (new)

**Verified?** Yes. Every file has 0 carriage-return bytes
(`tr -cd '\r' < FILE | wc -c`), and `git diff CLAUDE.md` shows no content
change apart from the new rule. Not committed.
