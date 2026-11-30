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
1. **Hook: block heredoc / `sed -i` file writes in Bash** (`.claude/hooks/` + PreToolUse in `.claude/settings.json`).
   Evidence: rule in CLAUDE.md + lesson [[Use the Edit tool, not shell tricks, on Windows]], still broke on 30 Nov.
2. **CLAUDE.md line (git words):** "Push finished work without asking, merge finished branches into `main` (no PR
   unless Egor asks), and push commits from his other sessions too; ask in plain words, never in git ids."
   Evidence: 17 Nov (T1 hold), 24 Nov (PR / "why not push"). Lesson [[Do not hold a push over git words]].
3. **CLAUDE.md line (worktree):** "If this session is in a worktree, after pushing `main` pull it into
   `C:\Users\Egor\Desktop\etz-plotter` and say so." Only in user memory now; a cloud or new-account session misses it.
   Evidence: 24 Nov. Lesson [[Files in a worktree are invisible to Egor]].
4. **CLAUDE.md line (built parts):** "Before changing a printed part or board, check `docs/print_log.md` / the pcb
   rule: if it is built, say so and prefer a fix that leaves it." Evidence: 23 Oct driver board revert, 9 Nov coupons.
   Lesson [[Ask what is already built before changing it]].
5. **Stale facts** (main session fixes): CLAUDE.md "not built yet (29 Oct)" (Egor builds 1 Dec); X rail ~255 mm per
   Egor 30 Nov vs "MGN12 250" in `docs/status.md`; Egor's v2.18/v2.19 part edits exist only in his zip
   (`ETZ_v2_19_models.zip`), the next export would overwrite them; `docs/print_log.md` has no PCB rows.

## History
- 2026-11-30: agent created at Egor's request. Sources: `tools/transcript_digest.py` (Egor's messages from all
  session transcripts), git log, vault lessons, CLAUDE.md, `.claude/` rules, hooks and skills, memory.
- 2026-11-30, first run (12 Oct - 30 Nov): 3 new lessons, heredoc lesson updated, proposals 1-5 above. Not counted as
  Claude mistakes: 24 Oct motor shaking (a loose connection), "why do we need X" questions (normal learning;
  `components.csv` has the reasons).
