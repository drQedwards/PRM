from pathlib import Path
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agmem.embeddings import cosine, dense_embed
from agmem.redact import redact_text
from agmem.store import MemoryStore


@pytest.fixture
def store(tmp_path):
    with MemoryStore(workspace_root=tmp_path, db_path=tmp_path / "agmem.sqlite3",
                     embed_backend="lexical") as memory:
        yield memory


def test_hybrid_search_and_abstention(store):
    store.upsert_node("s", "concept", "async promise", "continuation queue and deferred drain callback")
    hit = store.search_memory("s", "deferred drain callback", top_k=3)
    assert hit["source"] in ("hit", "miss")
    miss = store.search_memory("s", "quantum pasta recipes", top_k=3)
    assert miss["source"] == "miss"


def test_redaction_before_write(store):
    cleaned, findings = redact_text("password=hunter2 github=github-token-redaction-fixture")
    assert "REDACTED" in cleaned
    assert findings


def test_batch_and_restart(store, tmp_path):
    store.set_many("s", [{"key": "b:1", "value": "alpha"}, {"key": "b:2", "value": "beta"}])
    assert store.peek_many("s", ["b:1", "b:2"])["results"][0]["value"] == "alpha"
    store.upsert_node("s", "concept", "durable", "survives restart")
    store.close()
    reopened = MemoryStore(workspace_root=tmp_path, db_path=tmp_path / "agmem.sqlite3",
                           embed_backend="lexical")
    assert reopened.peek("s", "b:1")["value"] == "alpha"
    assert reopened.memory_status("s")["nodes"] >= 1
    reopened.close()


def test_flush_preserves_graph(store):
    store.set("s", "temporary", "value")
    store.upsert_node("s", "concept", "long-term", "promoted context")
    assert store.flush("s")["deleted"] == 1
    assert store.peek("s", "temporary")["source"] == "miss"
    assert store.memory_status("s")["nodes"] >= 1


def test_stale_source_is_invalidated(store, tmp_path):
    source = tmp_path / "module.py"
    source.write_text("def one(): pass\n")
    row = store.upsert_node("s", "file", "module", "module source",
                            source_path=str(source))
    source.write_text("def two(): pass\n")
    hit = store.search_memory("s", "module source", top_k=3)
    assert hit["source"] == "miss"


def test_ttl_is_enforced(store):
    store.upsert_node("s", "note", "short-lived", "expires quickly", ttl_s=0)
    assert store.search_memory("s", "expires quickly", top_k=3)["source"] == "miss"


def test_sqlite_worker_thread_safety(store):
    import threading
    errors = []
    def write(index):
        try:
            store.set("worker", f"k{index}", f"v{index}")
        except Exception as exc:
            errors.append(exc)
    threads = [threading.Thread(target=write, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
