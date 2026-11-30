---
tags: [lesson]
updated: 2026-11-30
---
# Files in a worktree are invisible to Egor

**What happened:** 24 Nov: a session worked in a git worktree (`.claude/worktrees/...`). Egor looked in his own folder
`C:\Users\Egor\Desktop\etz-plotter` and asked why the files were made "in the old conversation folder".

**Rule:** Egor opens files and STEPs only from his main folder. After pushing to `main` from a worktree, pull `main`
into his folder (`git pull --ff-only`, check `git status` first) and tell him the files are there. Saved in memory
(`feedback-main-folder`).

Related: [[Agent Protocol]], [[Commit and push right away - sessions die]], [[Do not hold a push over git words]]
