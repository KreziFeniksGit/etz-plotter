#!/usr/bin/env bash
# PreToolUse hook on Bash: block shell tricks that write files, because on Windows (Git Bash) heredocs and sed -i
# mangle CRLF, backslashes and Cyrillic text (lesson: "Use the Edit tool, not shell tricks, on Windows"; it still
# happened on 30 Nov with the rule in CLAUDE.md, so it is a hook now - proposal 1 in vault/Improvement Log.md).
# Blocks: sed -i, cat/tee heredocs into a file, python run from a heredoc. Allows heredoc commit messages etc.
# Exit 2 = the Bash call is refused and Claude gets the message on stderr.
input=$(cat)
why=""
if printf '%s' "$input" | grep -Eq '\bsed +(-[A-Za-z]*i|--in-place)'; then
  why="sed -i edits a file in place"
elif printf '%s' "$input" | grep -Eq '\bcat +(>>?|<<[^|;&]*>>?) *[^ &/]|\btee +(-a +)?[^ -][^|;&]*<<|<<[^|;&]*\| *tee +[^ -]'; then
  why="a cat/tee heredoc writes a file"
elif printf '%s' "$input" | grep -Eq '\b(python3?|py) +(-[A-Za-z0-9]+ +)*- *<<'; then
  why="Python code from a heredoc (backslashes get mangled)"
fi
[ -z "$why" ] && exit 0
echo "Blocked: $why. On Windows this mangles files. Use the Write / Edit tools (write a script file to the scratchpad, then run it)." >&2
exit 2
