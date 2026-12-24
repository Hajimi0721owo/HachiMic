"""Read a completed Gemini reply from the Antigravity App's local transcript."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time


_BRAIN = Path.home() / ".gemini" / "antigravity" / "brain"
_ID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", re.I)
_GEMINI = re.compile(r"(?:models/)?gemini(?:[-_. ]|$)", re.I)


def _gemini(name):
    return isinstance(name, str) and _GEMINI.match(name)


def conversation(event: dict) -> str | None:
    """Validate the Stop event without touching the filesystem."""
    if not isinstance(event, dict) or event.get("hookEventName") != "Stop":
        return None
    cid = event.get("conversationId")
    if not isinstance(cid, str) or not _ID.fullmatch(cid) or event.get("rootConversationId") != cid:
        return None
    if (not _gemini(event.get("modelName")) or event.get("error") or event.get("toolCalls")
            or event.get("tool_calls") or event.get("fullyIdle") is False
            or event.get("terminationReason") not in ("NO_TOOL_CALL", "TERMINAL_STEP_TYPE")):
        return None
    # A hook may point to another log. Never open its path, even for the App.
    hint = event.get("transcriptPath", "")
    if not isinstance(hint, str) or re.search(r"(?:^|[\\/])antigravity-(cli|ide)(?:[\\/]|$)", hint, re.I):
        return None
    return cid


def _latest(path, cid, when):
    if path.resolve(strict=True) != path:
        return None
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not abs(info.st_mtime - when) < 15:
        return None
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            return None
        end = info.st_size
        start = max(0, end - 1024 * 1024)
        stream.seek(start)
        raw = stream.read(end - start)
        if len(raw) != end - start or os.fstat(stream.fileno()).st_mtime_ns != info.st_mtime_ns:
            return None
    rows = raw.splitlines(keepends=True)
    if start:
        rows = rows[1:]  # The first record may be incomplete.
    for line in reversed(rows):
        end -= len(line)
        if not line.strip():
            continue
        row = json.loads(line)
        if (not isinstance(row, dict) or row.get("source") in ("USER_EXPLICIT", "USER", "TOOL")
                or row.get("type") in ("USER_INPUT", "TOOL_CALL", "TOOL_RESULT") or row.get("error")
                or row.get("tool_calls") or row.get("toolCalls")
                or row.get("status") in ("ERROR", "FAILED", "CANCELLED", "CANCELED", "PENDING")):
            return None
        if row.get("type") != "PLANNER_RESPONSE":
            continue
        text = row.get("content")
        missing = row.get("truncated_fields") or row.get("truncatedFields") or []
        if (row.get("source") != "MODEL" or row.get("status") != "DONE"
                or not _gemini(row.get("model")) or row.get("truncated")
                or any(field in missing for field in ("content", "tool_calls", "toolCalls"))
                or not isinstance(text, str) or not text.strip()):
            return None
        key = hashlib.sha256(f"{cid.lower()}:{end}:{text}".encode()).hexdigest()
        return key, text.strip()
    return None


def final_reply(cid: str, when: float) -> tuple[str, str] | None:
    """Return a stable turn key and visible text, allowing a short delay for the final flush."""
    if not isinstance(cid, str) or not _ID.fullmatch(cid) or not isinstance(when, (int, float)):
        return None
    path = _BRAIN / cid / ".system_generated" / "logs" / "transcript.jsonl"
    for delay in (0, .06, .18, .35, .60):
        if delay:
            time.sleep(delay)
        try:
            reply = _latest(path, cid, when)
            if reply:
                return reply
        except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
            continue
    return None
