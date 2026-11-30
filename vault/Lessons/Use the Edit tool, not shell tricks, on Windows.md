---
tags: [lesson]
updated: 2026-11-06
---
# Use the Edit tool, not shell tricks, on Windows

**What happened:** The Bash tool is Git Bash: heredoc patches and `sed -i` broke CRLF files and Cyrillic text several times.

**Still happening:** 30 Nov a heredoc mangled a backslash again, with this rule already in CLAUDE.md. The rule is not
enough on its own: a hook is proposed in [[Improvement Log]].

**Rule:** Edit files with the Edit / Write tools; use Python scripts only for bulk generated files.

Related: [[Agent Protocol]], [[A failed command in a chain silently skips the rest]]
