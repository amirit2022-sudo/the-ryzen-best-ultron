"""Local, searchable text archive of user/JARVIS conversation turns."""
from __future__ import annotations

import json
import re
import threading
from collections import deque
from datetime import datetime
from pathlib import Path
import sys
import uuid


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


ARCHIVE_PATH = _base_dir() / "memory" / "conversations.jsonl"
_lock = threading.RLock()
_WORDS = re.compile(r"[^\W_]+", re.UNICODE)
_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "did", "do",
    "for", "from", "had", "has", "have", "he", "her", "him", "his", "i",
    "in", "is", "it", "its", "me", "my", "of", "on", "or", "our", "she",
    "that", "the", "their", "them", "they", "this", "to", "was", "we",
    "were", "what", "when", "where", "which", "who", "why", "with", "you",
    "your",
}


def new_session_id() -> str:
    return uuid.uuid4().hex


def append_message(session_id: str, speaker: str, text: str) -> dict | None:
    """Append one completed transcript message; audio and images are never saved."""
    role = str(speaker or "").strip().lower()
    content = str(text or "").strip()
    if role not in {"user", "assistant"}:
        raise ValueError("Conversation archive speaker must be user or assistant.")
    if not content:
        return None

    record = {
        "session_id": str(session_id or ""),
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "speaker": role,
        "text": content,
    }
    with _lock:
        ARCHIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with ARCHIVE_PATH.open("a", encoding="utf-8", newline="\n") as archive:
            archive.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def _read_records():
    if not ARCHIVE_PATH.exists():
        return
    with _lock:
        with ARCHIVE_PATH.open("r", encoding="utf-8") as archive:
            for line_number, line in enumerate(archive, 1):
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    print(f"[ConversationMemory] Skipping corrupt line {line_number}: {exc}")
                    continue
                if (isinstance(record, dict)
                        and record.get("speaker") in {"user", "assistant"}
                        and isinstance(record.get("text"), str)):
                    yield record


def recent_messages(limit: int = 100) -> list[dict]:
    count = max(1, min(500, int(limit)))
    return list(deque(_read_records() or (), maxlen=count))


def search_messages(query: str, limit: int = 6) -> list[dict]:
    """Find relevant older turns locally, returning selected turns chronologically."""
    count = max(1, min(20, int(limit)))
    tokens = [
        word.casefold() for word in _WORDS.findall(str(query or ""))
        if len(word) > 1 and word.casefold() not in _STOP_WORDS
    ][:12]
    if not tokens:
        return recent_messages(count)

    records = list(_read_records() or ())
    ranked = []
    phrase = " ".join(tokens)
    for index, record in enumerate(records):
        text = record["text"]
        folded = text.casefold()
        words = {word.casefold() for word in _WORDS.findall(folded)}
        score = sum(1 for token in set(tokens) if token in words)
        normalized = " ".join(_WORDS.findall(folded))
        if phrase and phrase in normalized:
            score += 2
        if score:
            ranked.append((score, index, record))
    selected = sorted(ranked, key=lambda item: (item[0], item[1]), reverse=True)[:count]
    selected_indices = {index for _, index, _ in selected}
    for _, index, record in selected:
        for neighbor_index in (index - 1, index + 1):
            if len(selected_indices) >= count:
                break
            if not 0 <= neighbor_index < len(records):
                continue
            neighbor = records[neighbor_index]
            if (neighbor.get("session_id") == record.get("session_id")
                    and neighbor.get("speaker") != record.get("speaker")):
                selected_indices.add(neighbor_index)
    return [records[index] for index in sorted(selected_indices)]


def clear_archive() -> None:
    """Delete the local conversation archive."""
    with _lock:
        ARCHIVE_PATH.unlink(missing_ok=True)
