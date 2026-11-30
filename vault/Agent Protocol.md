---
tags: [hub, meta]
updated: 2026-11-06
---
# Agent Protocol

How Claude works here. Full text: `CLAUDE.md` and `.claude/rules/*.md` (cad, firmware, laptop, pcb load by path).

- **Read first:** `docs/status.md`, then the hub of the area.
- **Doubt, compare, research, find risks** for features and design choices (not for small fixes) - Egor's request 27 Oct.
- **Check your own work** with the area's checks; report failures honestly: [[Say plainly what was only compiled or simulated]].
- **Commit and push right away**: [[Commit and push right away - sessions die]]. A stop hook enforces it: [[Rules that cannot bend belong in hooks]].
- **Git with Egor:** push without asking, no PR, plain words: [[Do not hold a push over git words]]; worktree work must reach his folder: [[Files in a worktree are invisible to Egor]].
- **Before changing a part:** [[Ask what is already built before changing it]].
- **Windows shell:** [[Use the Edit tool, not shell tricks, on Windows]], [[A failed command in a chain silently skips the rest]].
- **Never guess** a bought-part size: [[Never guess a bought-part dimension - mark VERIFY]].
- **Separate sessions** for separate jobs (firmware v5, theory prep); verify their result before telling Egor it is done.
- **Learn:** a correction made twice becomes a rule (CLAUDE.md or a rule file) and a [[Lessons Index]] entry.
  The `self-improver` agent reviews past sessions and proposes these rules; its memory: [[Improvement Log]].
- Talks to [[Egor]] plainly; theory in Russian.
