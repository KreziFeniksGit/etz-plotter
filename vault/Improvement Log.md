---
tags: [hub, meta]
updated: 2026-11-30
---
# Improvement Log

Memory of the `self-improver` agent (`.claude/agents/self-improver.md`): what it reviewed, what it proposed, what
Egor accepted or rejected. It reads this first on every run. Mistakes become [[Lessons Index]] entries; rules about how
Claude works are in [[Agent Protocol]].

**Reviewed up to:** 2026-11-30 (all 8 transcripts from 12 Oct, 112 commits).

## Open proposals
5. **Stale facts** (main session fixes): CLAUDE.md "not built yet (29 Oct)" (Egor builds 1 Dec); X rail ~255 mm per
   Egor 30 Nov vs "MGN12 250" in `docs/status.md`; Egor's v2.18/v2.19 part edits exist only in his zip
   (`ETZ_v2_19_models.zip`), the next export would overwrite them; `docs/print_log.md` has no PCB rows.

## History
- 2026-11-30: agent created at Egor's request. Sources: `tools/transcript_digest.py` (Egor's messages from all
  session transcripts), git log, vault lessons, CLAUDE.md, `.claude/` rules, hooks and skills, memory.
- 2026-11-30, first run (12 Oct - 30 Nov): 3 new lessons, heredoc lesson updated, proposals 1-5 above. Not counted as
  Claude mistakes: 24 Oct motor shaking (a loose connection), "why do we need X" questions (normal learning;
  `components.csv` has the reasons).
- 2026-11-30, **Egor accepted proposals 1-4**, applied the same day:
  1. Hook `.claude/hooks/no_shell_edits.sh` (PreToolUse on Bash): blocks `sed -i`, cat/tee heredocs into files, Python
     from a heredoc; heredoc commit messages still allowed (13 test commands checked). Lesson
     [[Use the Edit tool, not shell tricks, on Windows]].
  2. CLAUDE.md: push without asking, no PR, plain words ([[Do not hold a push over git words]]).
  3. CLAUDE.md: worktree -> pull his real folder ([[Files in a worktree are invisible to Egor]]).
  4. CLAUDE.md: check what is built before changing it ([[Ask what is already built before changing it]]).
  Next run: check whether any of these four mistakes happened again; if yes, the fix did not work.
