"""Digest of Egor's own messages from the Claude Code session transcripts of this project.

Used by the self-improver agent (.claude/agents/self-improver.md) to find corrections, interruptions and repeated
requests without reading 50 MB transcript files. Standard library only.

    python tools/transcript_digest.py                     # all sessions
    python tools/transcript_digest.py --since 2026-11-20  # only messages after this date (UTC)
    python tools/transcript_digest.py --flagged           # only messages that look like corrections

Each line: time, session id (first 8 chars), [FLAG] if it looks like a correction, then the message.
Before each Egor message, the last thing Claude said (shortened) is printed with "  claude:" for context.
Transcripts live in ~/.claude/projects/<dir>/*.jsonl; all dirs whose name contains "etz-plotter" are read
(the main folder and every worktree). They are private: never copy them into the repo, only the lessons.
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.join(os.path.expanduser("~"), ".claude", "projects")
FLAG_RE = re.compile(
    r"\b(no|nope|wrong|why did|why do|dont|don't|stop|wait|chill|not that|again|i said|i told|"
    r"instead|nvm|undo|revert|broke|forgot|didnt|didn't|still)\b|interrupted by user", re.I)
SKIP_PREFIX = ("<system-reminder", "<command-", "<local-command", "<relay", "<wake", "<side-sessions",
               "<ci-monitor", "<task-notification", "Caveat:", "This session is being continued")


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                parts.append(b.get("text", ""))
            elif isinstance(b, dict) and b.get("type") == "tool_result":
                return None  # tool output, not a human message
        return "\n".join(parts)
    return None


def clean(t):
    t = re.sub(r"<system-reminder>.*?</system-reminder>", "", t, flags=re.S)
    return re.sub(r"\s+", " ", t).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="", help="YYYY-MM-DD, keep messages at or after this date")
    ap.add_argument("--flagged", action="store_true", help="only messages that look like corrections")
    ap.add_argument("--max", type=int, default=600, help="max chars per message")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    files = [f for d in glob.glob(os.path.join(ROOT, "*etz-plotter*")) for f in glob.glob(os.path.join(d, "*.jsonl"))]
    rows = []
    for f in files:
        last_claude = ""
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                msg = r.get("message") or {}
                if r.get("type") == "assistant":
                    t = text_of(msg.get("content"))
                    if t and t.strip():
                        last_claude = clean(t)
                    continue
                if r.get("type") != "user" or r.get("isMeta") or r.get("isSidechain"):
                    continue
                t = text_of(msg.get("content"))
                if not t:
                    continue
                t = clean(t)
                if not t or t.startswith(SKIP_PREFIX):
                    continue
                ts = r.get("timestamp", "")[:16].replace("T", " ")
                if a.since and ts < a.since:
                    continue
                flag = bool(FLAG_RE.search(t))
                if a.flagged and not flag:
                    continue
                rows.append((ts, r.get("sessionId", "")[:8], flag, t[:a.max], last_claude[-250:]))
    rows.sort()
    for ts, sid, flag, t, ctx in rows:
        if ctx:
            print(f"  claude: ...{ctx}")
        print(f"{ts} {sid} {'[FLAG] ' if flag else ''}EGOR: {t}\n")
    print(f"# {len(rows)} messages from {len(files)} transcript files", file=sys.stderr)


if __name__ == "__main__":
    main()
