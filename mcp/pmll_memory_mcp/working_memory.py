"""Serve a selected short-term KV slot as working-memory context."""

from __future__ import annotations

from typing import Any, Dict, Optional

from .kv_store import PMMemoryStore


def serve_working_memory(
    store: PMMemoryStore,
    *,
    key: Optional[str] = None,
    index: Optional[int] = None,
) -> Dict[str, Any]:
    """Return a KV payload in a context-ready working-memory envelope."""
    slot = store.read_slot(key=key, index=index)
    if slot is None:
        return {"status": "miss", "working_memory": None}

    slot_key, value, slot_index = slot
    return {
        "status": "loaded",
        "working_memory": {
            "key": slot_key,
            "content": value,
            "slot_index": slot_index,
        },
    }
