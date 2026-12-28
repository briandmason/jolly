"""Fast tail reader and scanner for local Antigravity (`agy`) transcript token counts."""
from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import time
from pathlib import Path

from jolly_identity import NAME, NAME_RE

DEFAULT_TAIL_BYTES = 64 * 1024
FALLBACK_TAIL_BYTES = 512 * 1024
DEFAULT_RECENT_SECONDS = 12 * 3600
HANDOFF_RE = re.compile(r"^(?:STOP|CANCEL|RETIRE|STATUS|REHOME)\b", re.IGNORECASE)
MSG_SENDER_RE = re.compile(r"\[Message\][^\n]*\bsender=([^\s\]]+)")
USER_REQUEST_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)
UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
SLASH_CMD_RE = re.compile(r"^/[A-Za-z][A-Za-z0-9_-]*(?:\s|$)")
SYNTHETIC_PREFIX_RE = re.compile(
    r"^(?:\[(?:BOARD\b|Message\]|CONTEXT\b|LOAD\b)|<(?:command-name|command-message|local-command-|task-notification|system-reminder)\b)"
)
RESUME_MARKER_RE = re.compile(r"<!--\s*resume-prompt\s*-->", re.IGNORECASE)
REHOME_CUE_RE = re.compile(r"\bREHOME\s*:", re.IGNORECASE)
REPORT_COMPLETION_UUID_RE = re.compile(
    r"\breport\s+completion\s+to\s+[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
RESUME_COORD_RE = re.compile(
    r"^Resume\b[^\n]{0,100}\b(?:coordination|overlord|session|from\s+(?:Claude\s+Code|agy|Antigravity)\s+session)\b",
    re.IGNORECASE,
)
RESUME_START_RE = re.compile(r"^(?:Resume|Continue)\b", re.IGNORECASE)
CONTINUE_THREAD_RE = re.compile(r"^Continue\s+(?:thread\s+#\d+|from\s+#\d+|work\s+on\b)", re.IGNORECASE)
USAGE_PROBE_RE = re.compile(r"^reply with the single word ok\.?$", re.IGNORECASE)
SPAWN_AGENT_RE = re.compile(r"^You are @[A-Za-z0-9_./-]+", re.IGNORECASE)
CI_WATCH_RE = re.compile(
    r"^(?:The CI watcher armed by your last git push\b|CI (?:FAILED|STALLED) on\b|XCODE CLOUD FAILED on\b)",
    re.IGNORECASE,
)
SESSION_PROFILE_RE = re.compile(r"^session-profile:\s+a background command\b", re.IGNORECASE)
WORKER_ORDER_RE = re.compile(rf"^{NAME_RE}'s verbatim request \(order #\d+\):", re.IGNORECASE)
FORWARDED_BEN_RE = re.compile(
    rf"^(?:===\s*FORWARDED VERBATIM FROM\b|{NAME_RE} \(#\d+(?:, [^)\n]+)?\):|Additional verbatim requirement from {NAME_RE} \(#\d+\))",
    re.IGNORECASE,
)


def is_synthetic_user_prompt(text: str) -> bool:
    """True for non-human / automated / /clear resume prompts that must never be recorded or quoted as Ben."""
    s = _clean_user_request_text(text)
    if not s:
        return True
    # Unwrap <pasted_content ...> wrapper so pasted [BOARD -- ...] wakes are caught as synthetic too.
    unwrapped = re.sub(r"^<pasted_content\b[^>]*>\s*", "", s, flags=re.IGNORECASE)
    unwrapped = re.sub(r"\s*</pasted_content>\s*$", "", unwrapped, flags=re.IGNORECASE).strip()
    for cand in (s, unwrapped):
        if not cand:
            continue
        if SLASH_CMD_RE.match(cand):
            return True
        if SYNTHETIC_PREFIX_RE.match(cand):
            return True
        if RESUME_MARKER_RE.search(cand):
            return True
        if REHOME_CUE_RE.search(cand) and UUID_RE.search(cand):
            return True
        if REPORT_COMPLETION_UUID_RE.search(cand):
            return True
        if RESUME_COORD_RE.search(cand):
            return True
        if RESUME_START_RE.match(cand) and UUID_RE.search(cand):
            return True
        if CONTINUE_THREAD_RE.match(cand):
            return True
        if USAGE_PROBE_RE.match(cand):
            return True
        if SPAWN_AGENT_RE.match(cand):
            return True
        if CI_WATCH_RE.match(cand):
            return True
        if SESSION_PROFILE_RE.match(cand):
            return True
        if WORKER_ORDER_RE.match(cand):
            return True
        if FORWARDED_BEN_RE.match(cand):
            return True
    return False


def _clean_user_request_text(raw: str) -> str:
    """Strip Antigravity <USER_REQUEST>/<ADDITIONAL_METADATA> wrappers while preserving Ben's exact raw text."""
    text = (raw or "").replace("\r\n", "\n")
    m = USER_REQUEST_RE.search(text)
    if m:
        return m.group(1).strip()
    return text.strip()


def _extract_claude_user_text(rec: dict) -> str:
    """Extract human prompt text from a Claude Code JSONL user record (skipping tool results / meta)."""
    if rec.get("isMeta") or rec.get("isSidechain"):
        return ""
    msg = rec.get("message")
    if not isinstance(msg, dict) or msg.get("role") != "user":
        return ""
    content = msg.get("content")
    if isinstance(content, str):
        return _clean_user_request_text(content)
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                t = str(item.get("text") or "").strip()
                if t:
                    parts.append(t)
        return _clean_user_request_text("\n".join(parts))
    return ""


def extract_user_turns(
    conversation_id: str,
    *,
    transcript_file: str = "",
    turns: int = 1,
    max_bytes: int = 2 * 1024 * 1024,
) -> list[dict]:
    """Return Ben's exact verbatim human messages from the last `turns` turn(s) of a session transcript.

    Groups consecutive human messages (e.g. two rapid messages sent before the agent replied)
    into a single turn so multi-message bursts are never split. Works on both Antigravity
    `transcript.jsonl` (`source=USER_EXPLICIT`, `type=USER_INPUT`) and Claude Code `.jsonl`.
    """
    if turns <= 0:
        return []
    tp: Path | None = None
    if transcript_file:
        cand = Path(transcript_file).expanduser()
        if cand.is_file():
            tp = cand
    if tp is None:
        tp = transcript_path(conversation_id)
    if tp is None or not tp.is_file():
        return []
    try:
        sz = tp.stat().st_size
        with tp.open("rb") as fh:
            if sz > max_bytes:
                fh.seek(sz - max_bytes)
                fh.readline()  # discard partial line
            raw_lines = fh.read().splitlines()
    except OSError:
        return []

    grouped_turns: list[list[dict]] = []
    cur_turn: list[dict] = []
    for raw in raw_lines:
        if not raw.strip():
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        rtype = rec.get("type")
        source = rec.get("source")
        # Antigravity format
        if rtype == "USER_INPUT" and source in ("USER_EXPLICIT", "USER", None):
            txt = _clean_user_request_text(str(rec.get("content") or ""))
            if txt and not is_synthetic_user_prompt(txt):
                cur_turn.append({"created_at": str(rec.get("created_at") or ""), "text": txt})
            continue
        if rtype == "PLANNER_RESPONSE":
            if (rec.get("content") or "").strip() and cur_turn:
                grouped_turns.append(cur_turn)
                cur_turn = []
            continue
        # Claude Code format
        if rtype == "user":
            txt = _extract_claude_user_text(rec)
            if txt and not is_synthetic_user_prompt(txt):
                cur_turn.append({"created_at": str(rec.get("timestamp") or ""), "text": txt})
            continue
        if rtype == "assistant":
            if cur_turn:
                grouped_turns.append(cur_turn)
                cur_turn = []
    if cur_turn:
        grouped_turns.append(cur_turn)
    if not grouped_turns:
        return []
    selected = grouped_turns[-turns:]
    return [msg for turn in selected for msg in turn]


def is_wakeup_turn_after_answered_user(
    conversation_id: str,
    *,
    transcript_file: str = "",
    max_bytes: int = 2 * 1024 * 1024,
) -> bool:
    """True when the caller's latest Ben USER_INPUT already got a visible reply and the current turn
    was triggered by a subsequent `[Message]` wakeup (subagent/background task completion)."""
    tp: Path | None = None
    if transcript_file:
        cand = Path(transcript_file).expanduser()
        if cand.name == "transcript_full.jsonl" and (cand.parent / "transcript.jsonl").is_file():
            cand = cand.parent / "transcript.jsonl"
        if cand.is_file():
            tp = cand
    if tp is None:
        tp = transcript_path(conversation_id)
    if tp is None or not tp.is_file():
        return False
    try:
        sz = tp.stat().st_size
        with tp.open("rb") as fh:
            if sz > max_bytes:
                fh.seek(sz - max_bytes)
                fh.readline()
            raw_lines = fh.read().splitlines()
    except OSError:
        return False

    answered_user = False
    wakeup_after_answer = False
    for raw in raw_lines:
        if not raw.strip():
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        rtype = rec.get("type")
        source = rec.get("source")
        if rtype == "USER_INPUT" and source in ("USER_EXPLICIT", "USER", None):
            if _clean_user_request_text(str(rec.get("content") or "")):
                answered_user = False
                wakeup_after_answer = False
            continue
        if rtype == "PLANNER_RESPONSE":
            if (rec.get("content") or "").strip():
                answered_user = True
            continue
        if rtype == "SYSTEM_MESSAGE" and answered_user:
            if "[Message]" in str(rec.get("content") or ""):
                wakeup_after_answer = True
            continue
    return wakeup_after_answer


def quote_markdown(text: str) -> str:
    """Format verbatim text as a clean Markdown blockquote without altering any words."""
    lines = (text or "").replace("\r\n", "\n").splitlines()
    if not lines:
        return ">"
    return "\n".join(f"> {line}" if line else ">" for line in lines)


def unquote_markdown(text: str) -> str:
    """Strip one level of leading Markdown blockquote markers (`> ` or `>`) per line."""
    return re.sub(r"(?m)^>[ \t]?", "", (text or "").replace("\r\n", "\n"))


def format_verbatim_user_block(messages: list[dict], *, header: str = f"{NAME}:") -> str:
    """Format extracted Ben messages untouched as clean Markdown blockquotes."""
    if not messages:
        return ""
    parts: list[str] = []
    for msg in messages:
        ts = (msg.get("created_at") or "").strip()
        hdr = f"{header[:-1]} ({ts}):" if ts and header.endswith(":") else header
        parts.append(f"{hdr}\n{quote_markdown((msg.get('text') or '').strip())}")
    return "\n\n".join(parts)


def missing_verbatim_user_messages(
    handoff_text: str,
    messages: list[dict],
    *,
    min_chars: int = 25,
) -> list[str]:
    """Return any substantive Ben message (>= min_chars) not literally present verbatim (raw or `>`-quoted)."""
    haystack = (handoff_text or "").replace("\r\n", "\n")
    unquoted = unquote_markdown(haystack)
    missing: list[str] = []
    for msg in messages:
        needle = (msg.get("text") or "").replace("\r\n", "\n").strip()
        if len(needle) < min_chars:
            continue
        if needle not in haystack and needle not in unquoted:
            missing.append(needle)
    return missing


def agy_brain_dir() -> Path:
    raw = os.environ.get("AGY_BRAIN_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".gemini" / "antigravity-cli" / "brain"


def transcript_path(conversation_id: str) -> Path | None:
    cid = (conversation_id or "").strip()
    if not cid or "/" in cid or "\\" in cid or ".." in cid:
        return None
    return agy_brain_dir() / cid / ".system_generated" / "logs" / "transcript.jsonl"


def read_transcript_tokens(path: Path, *, tail_bytes: int = DEFAULT_TAIL_BYTES) -> int:
    """Return latest prompt token count (cache_read_tokens + input_tokens) from transcript.jsonl, or 0."""
    try:
        sz = path.stat().st_size
    except OSError:
        return 0
    if sz <= 0:
        return 0

    windows = (tail_bytes, FALLBACK_TAIL_BYTES) if sz > tail_bytes and FALLBACK_TAIL_BYTES > tail_bytes else (tail_bytes,)
    for window in windows:
        try:
            with path.open("rb") as fh:
                fh.seek(max(0, sz - window))
                data = fh.read()
        except OSError:
            return 0
        for line in reversed(data.splitlines()):
            if b"cache_read_tokens" not in line and b"input_tokens" not in line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            cr = rec.get("cache_read_tokens")
            inp = rec.get("input_tokens")
            if cr is None and inp is None:
                continue
            try:
                total = int(cr or 0) + int(inp or 0)
            except (TypeError, ValueError):
                continue
            if total > 0:
                return total
    return 0


def agy_conversation_tokens(conversation_id: str, *, tail_bytes: int = DEFAULT_TAIL_BYTES) -> int:
    tp = transcript_path(conversation_id)
    if tp is None:
        return 0
    return read_transcript_tokens(tp, tail_bytes=tail_bytes)


def is_bloat_handoff_message(message: str, *, max_chars: int = 400) -> bool:
    """True only for short explicit STOP/CANCEL/RETIRE/STATUS/REHOME handoff messages."""
    stripped = (message or "").strip()
    return 0 < len(stripped) <= max_chars and bool(HANDOFF_RE.match(stripped))


def parent_conversation_id(conversation_id: str) -> str:
    """Return the immediate parent conversation ID that spawned `conversation_id`, or '' if top-level."""
    cid = (conversation_id or "").strip()
    if not cid:
        return ""

    # 1. Antigravity conversation_summaries.db direct parent lookup.
    db = agy_brain_dir().parent / "conversation_summaries.db"
    if db.is_file():
        with contextlib.suppress(sqlite3.Error, OSError), contextlib.closing(
            sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=0.3)
        ) as conn:
            for sql in (
                "SELECT parent_conversation_id FROM conversation_summaries WHERE conversation_id = ?",
                "SELECT parent_id FROM conversation_parents WHERE conversation_id = ?",
            ):
                with contextlib.suppress(sqlite3.Error):
                    row = conn.execute(sql, (cid,)).fetchone()
                    if row and row[0]:
                        parent = str(row[0]).strip()
                        if parent and parent != cid:
                            return parent

    # 2. Conversation's own transcript head before first PLANNER_RESPONSE/USER_INPUT:
    #    subagent transcripts open with SYSTEM_MESSAGE `[Message] ... sender=<parent_id>`.
    tp = transcript_path(cid)
    if tp is not None:
        with contextlib.suppress(OSError), tp.open("rb") as fh:
            head = fh.read(16 * 1024)
            for line in head.splitlines()[:8]:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict):
                    continue
                rtype = rec.get("type")
                if rtype in ("PLANNER_RESPONSE", "USER_INPUT"):
                    break
                if rtype == "SYSTEM_MESSAGE":
                    m = MSG_SENDER_RE.search(str(rec.get("content") or ""))
                    if m:
                        sender = m.group(1).strip()
                        if sender and sender != cid:
                            return sender

    # 3. Runtime source metadata (parentConversationId or rootConversationId when different from cid).
    raw_meta = os.environ.get("ANTIGRAVITY_SOURCE_METADATA", "").strip()
    if raw_meta:
        with contextlib.suppress(ValueError, TypeError):
            meta = json.loads(raw_meta)
            if isinstance(meta, dict) and str(meta.get("conversationId") or "").strip() == cid:
                for key in ("parentConversationId", "rootConversationId"):
                    cand = str(meta.get(key) or "").strip()
                    if cand and cand != cid:
                        return cand

    return ""


def is_subagent_conversation(conversation_id: str) -> bool:
    """True when `conversation_id` is a child subagent spawned by another conversation."""
    return bool(parent_conversation_id(conversation_id))


def is_parent_conversation(caller_id: str, recipient_id: str) -> bool:
    """True when recipient_id is an ancestor/parent conversation that spawned caller_id.

    Subagents must always be able to report completion back to their parent even if the
    parent's own context is above full_k.
    """
    caller = (caller_id or "").strip()
    recip = (recipient_id or "").strip()
    if not caller or not recip or caller == recip:
        return False

    # Fast path: runtime source metadata directly names rootConversationId.
    raw_meta = os.environ.get("ANTIGRAVITY_SOURCE_METADATA", "").strip()
    if raw_meta:
        with contextlib.suppress(ValueError, TypeError):
            meta = json.loads(raw_meta)
            if isinstance(meta, dict) and str(meta.get("conversationId") or "").strip() == caller:
                if str(meta.get("rootConversationId") or "").strip() == recip or str(meta.get("parentConversationId") or "").strip() == recip:
                    return True

    # Walk parent chain up to 5 hops via shared parent_conversation_id().
    cur = caller
    seen = {caller}
    for _ in range(5):
        parent = parent_conversation_id(cur)
        if not parent or parent in seen:
            break
        if parent == recip:
            return True
        seen.add(parent)
        cur = parent
    return False


def scan_recent_agy_sessions(*, now: float | None = None, max_age_sec: int = DEFAULT_RECENT_SECONDS) -> list[dict]:
    """Scan local <AGY_BRAIN_DIR>/*/.system_generated/logs/transcript.jsonl modified within max_age_sec."""
    root = agy_brain_dir()
    if not root.is_dir():
        return []
    now_ts = time.time() if now is None else float(now)
    sessions: list[dict] = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return []
    for entry in entries:
        if not entry.is_dir(follow_symlinks=False):
            continue
        tp = Path(entry.path) / ".system_generated" / "logs" / "transcript.jsonl"
        try:
            st = tp.stat()
        except OSError:
            continue
        age_sec = now_ts - st.st_mtime
        if age_sec > max_age_sec:
            continue
        tokens = read_transcript_tokens(tp)
        sessions.append({
            "conversation_id": entry.name,
            "tokens": tokens,
            "ctx_k": tokens // 1000,
            "age_min": max(0, int(age_sec // 60)),
        })
    sessions.sort(key=lambda s: (-s["tokens"], s["conversation_id"]))
    return sessions


def find_recent_child_subagents(
    parent_id: str,
    *,
    now: float | None = None,
    max_age_sec: int = 1800,
) -> list[str]:
    """Return full conversation IDs of recent child subagents spawned by parent_id."""
    pid = (parent_id or "").strip()
    if not pid:
        return []
    root = agy_brain_dir()
    if not root.is_dir():
        return []
    now_ts = time.time() if now is None else float(now)
    children: list[tuple[float, str]] = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return []
    for entry in entries:
        if not entry.is_dir(follow_symlinks=False) or entry.name == pid:
            continue
        tp = Path(entry.path) / ".system_generated" / "logs" / "transcript.jsonl"
        try:
            st = tp.stat()
        except OSError:
            continue
        if now_ts - st.st_mtime > max_age_sec:
            continue
        if is_parent_conversation(entry.name, pid):
            children.append((st.st_mtime, entry.name))
    children.sort(key=lambda item: (-item[0], item[1]))
    return [cid for _, cid in children]
