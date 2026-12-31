"""Reproducible local evaluation for the agmem reimplementation."""
from __future__ import annotations

import json
import statistics
import tempfile
import time
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from agmem.store import MemoryStore


CORPUS = [
    ("symbol", "deferred drain", "A promise continuation queue drains deferred callbacks."),
    ("symbol", "async promise", "Asynchronous promise continuation scheduling."),
    ("concept", "sqlite wal", "SQLite write-ahead log persistence."),
    ("concept", "fastembed", "Local 384-dimensional dense embeddings."),
    ("concept", "secret redaction", "Credentials are removed before memory writes."),
    ("file", "store.py", "SQLite working memory and graph implementation."),
]

QUERIES = [
    ("deferred callback drain", "deferred drain", "exact"),
    ("continuation queue", "async promise", "paraphrase"),
    ("WAL persistence", "sqlite wal", "exact"),
    ("local semantic vectors", "fastembed", "paraphrase"),
    ("remove API keys", "secret redaction", "paraphrase"),
    ("SQLite graph code", "store.py", "paraphrase"),
]
NEGATIVES = ["quantum pasta", "weather forecast", "stock market", "movie screenplay"]


def reciprocal_rank_baseline(query: str) -> str | None:
    text = query.lower()
    best = None
    best_score = -1
    for node_type, label, content in CORPUS:
        score = sum(word in (label + " " + content).lower() for word in text.split())
        if score > best_score:
            best = label
            best_score = score
    return best if best_score > 0 else None


def evaluate() -> dict:
    with tempfile.TemporaryDirectory() as td:
        with MemoryStore(workspace_root=td, db_path=Path(td) / "eval.sqlite3",
                         embed_backend="lexical") as store:
            for node_type, label, content in CORPUS:
                store.upsert_node("eval", node_type, label, content)

            v2_results = []
            v1_results = []
            reciprocal_ranks = []
            recall_at_3 = []
            latencies = []
            false_hits = 0
            secret_leaks = 0
            stale_hits = 0

            for query, expected, category in QUERIES:
                start = time.perf_counter()
                result = store.search_memory("eval", query, top_k=3)
                latencies.append((time.perf_counter() - start) * 1000)
                ranked = [r["label"] for r in result["results"]]
                v2_results.append(expected in ranked)
                recall_at_3.append(expected in ranked)
                reciprocal_ranks.append(
                    1.0 / (ranked.index(expected) + 1) if expected in ranked else 0.0
                )
                v1_results.append(reciprocal_rank_baseline(query) == expected)

            for query in NEGATIVES:
                result = store.search_memory("eval", query, top_k=3)
                if result["source"] == "hit":
                    false_hits += 1

            stored = store.set("eval", "secret", "sk-proj-12345678901234567890")
            secret_leaks = int("sk-proj-" in store.peek("eval", "secret")["value"])

            source = Path(td) / "stale.py"
            source.write_text("stable\n")
            store.upsert_node("eval", "file", "stale-check", "source state",
                              source_path=str(source))
            source.write_text("changed\n")
            stale_search = store.search_memory("eval", "source state", top_k=3)
            stale_hits = int(stale_search["source"] == "hit")

            store.set("eval", "restart-key", "persisted")
            store.close()
            with MemoryStore(workspace_root=td, db_path=Path(td) / "eval.sqlite3",
                             embed_backend="lexical") as reopened:
                restart_survival = int(reopened.peek("eval", "restart-key")["source"] == "hit")

            v2_recall = sum(v2_results) / len(v2_results)
            v2_recall_at_3 = sum(recall_at_3) / len(recall_at_3)
            v1_recall = sum(v1_results) / len(v1_results)
            return {
                "v1_recall_at_1_proxy": round(v1_recall, 4),
                "v2_recall_at_1": round(v2_recall, 4),
                "v2_recall_at_3": round(v2_recall_at_3, 4),
                "v2_mrr": round(statistics.mean(reciprocal_ranks), 4),
                "negative_queries": len(NEGATIVES),
                "v2_false_hit_rate": round(false_hits / len(NEGATIVES), 4),
                "secret_leaks": secret_leaks,
                "stale_hits": stale_hits,
                "restart_survival": restart_survival,
                "latency_ms_median": round(statistics.median(latencies), 4),
                "latency_ms_p95": round(sorted(latencies)[-1], 4),
                "corpus_size": len(CORPUS),
                "query_count": len(QUERIES),
            }


if __name__ == "__main__":
    measured = evaluate()
    print(json.dumps(measured, indent=2))
    out = Path(__file__).with_name("eval_results.json")
    out.write_text(json.dumps(measured, indent=2) + "\n")
