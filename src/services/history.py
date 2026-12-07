"""Saved chats: each workspace (messages, models with every revision, runs,
sweeps, playground state) is stored as one compressed file, plus a small JSON
index so the sidebar can list chats without loading them.

Files live in ``$ORSTUDIO_DATA_DIR/history`` (default ``data/history``).  They
are pickles written by this app for this app — only open history files you
created yourself.
"""

from __future__ import annotations

import gzip
import json
import os
import pickle
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.services import usage

FORMAT_VERSION = 1
_LOCK = threading.Lock()


def root() -> Path:
    return Path(os.environ.get("ORSTUDIO_DATA_DIR") or "data") / "history"


def _file(chat_id: str) -> Path:
    return root() / f"{chat_id}.pkl.gz"


def _index_path() -> Path:
    return root() / "index.json"


# ---------------------------------------------------------------------------
#  Summaries
# ---------------------------------------------------------------------------

def tokens(ws: Any, model_id: Optional[str] = None) -> Dict[str, int]:
    total = usage.empty()
    for m in ws.messages:
        if m.get("usage") and (model_id is None or m.get("model_id") == model_id):
            total = usage.add(total, m["usage"])
    return total


def title(ws: Any) -> str:
    for m in ws.messages:
        if m["role"] == "user" and m.get("text"):
            lines = [l.strip() for l in m["text"].splitlines() if l.strip() and not l.strip().startswith(("from ", "import "))]
            line = (lines[0] if lines else "").lstrip("#").strip()
            if line:
                return line[:70]
    for record in ws.models.values():
        return record.name[:70]
    return "Untitled chat"


def summary(ws: Any) -> Dict[str, Any]:
    models = []
    for record in ws.models.values():
        stats = record.working.stats()
        done = [r for r in ws.runs_for(record.id) if r.status == "done" and r.result]
        last = done[-1].result if done else {}
        models.append({
            "id": record.id, "name": record.name, "class": record.working.problem_class(),
            "variables": stats["variables"], "constraints": stats["constraints"],
            "revisions": len(record.revision_order), "runs": len(record.run_ids),
            "status": last.get("status"), "kind": last.get("kind"), "objective": last.get("objective"),
            "solver": last.get("backend"), "tokens": tokens(ws, record.id)["total_tokens"],
        })
    questions = sum(1 for m in ws.messages if m["kind"] == "answer")
    return {
        "id": ws.chat_id, "title": title(ws), "created": ws.created, "updated": time.time(),
        "tokens": tokens(ws), "messages": len(ws.messages), "questions": questions,
        "models": models, "runs": len(ws.runs), "sweeps": len(ws.sweeps),
    }


def signature(ws: Any) -> Tuple:
    """Cheap fingerprint of everything worth saving; unchanged → no write."""
    return (
        ws.chat_id, len(ws.messages), ws.active_model_id,
        tuple((m["id"], bool(m.get("handled")), m.get("chosen")) for m in ws.messages if m.get("job_id") or m.get("chosen")),
        tuple((rid, r.status, r.historical) for rid, r in ws.runs.items()),
        tuple((mid, rec.working_version) for mid, rec in ws.models.items()),
        tuple((sid, s.status) for sid, s in ws.sweeps.items()),
    )


def worth_saving(ws: Any) -> bool:
    return bool(ws.messages or ws.models)


# ---------------------------------------------------------------------------
#  Storage
# ---------------------------------------------------------------------------

def _read_index() -> Dict[str, Dict[str, Any]]:
    try:
        return json.loads(_index_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_index(index: Dict[str, Dict[str, Any]]) -> None:
    path = _index_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(index, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


def save(ws: Any, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    meta = summary(ws)
    data = pickle.dumps({"version": FORMAT_VERSION, "workspace": ws, "extra": extra or {}}, protocol=pickle.HIGHEST_PROTOCOL)
    with _LOCK:
        root().mkdir(parents=True, exist_ok=True)
        path = _file(ws.chat_id)
        tmp = path.with_suffix(".tmp")
        with gzip.open(tmp, "wb", compresslevel=1) as fh:
            fh.write(data)
        os.replace(tmp, path)
        meta["disk_bytes"] = path.stat().st_size
        meta["memory_bytes"] = len(data)
        index = _read_index()
        index[ws.chat_id] = meta
        _write_index(index)
    return meta


def load(chat_id: str) -> Tuple[Any, Dict[str, Any]]:
    with gzip.open(_file(chat_id), "rb") as fh:
        payload = pickle.loads(fh.read())
    if payload.get("version") != FORMAT_VERSION:
        raise ValueError("This chat was saved by a different version of OR Studio.")
    return payload["workspace"], payload.get("extra", {})


def list_chats() -> List[Dict[str, Any]]:
    with _LOCK:
        index = _read_index()
    chats = [meta for chat_id, meta in index.items() if _file(chat_id).exists()]
    return sorted(chats, key=lambda m: m.get("updated", 0), reverse=True)


def delete(chat_id: str) -> None:
    with _LOCK:
        try:
            _file(chat_id).unlink()
        except FileNotFoundError:
            pass
        index = _read_index()
        if index.pop(chat_id, None) is not None:
            _write_index(index)


def human_bytes(n: Optional[float]) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"
