"""Tests for serving KV slots as working-memory context."""

import os
import sys

import pytest

MCP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, MCP_DIR)

from pmll_memory_mcp.kv_store import PMMemoryStore
from pmll_memory_mcp.working_memory import serve_working_memory


def test_serve_slot_by_key():
    store = PMMemoryStore()
    store.set("active-task", "Inspect the authentication flow")

    result = serve_working_memory(store, key="active-task")

    assert result == {
        "status": "loaded",
        "working_memory": {
            "key": "active-task",
            "content": "Inspect the authentication flow",
            "slot_index": 0,
        },
    }


def test_serve_slot_by_index():
    store = PMMemoryStore()
    store.set("active-task", "Inspect the authentication flow")

    result = serve_working_memory(store, index=0)

    assert result["working_memory"]["content"] == "Inspect the authentication flow"


def test_missing_slot_returns_miss():
    result = serve_working_memory(PMMemoryStore(), key="missing")

    assert result == {"status": "miss", "working_memory": None}


@pytest.mark.parametrize(
    ("key", "index"),
    [(None, None), ("active-task", 0)],
)
def test_selector_must_be_exactly_one_of_key_or_index(key, index):
    with pytest.raises(ValueError, match="exactly one"):
        serve_working_memory(PMMemoryStore(), key=key, index=index)
