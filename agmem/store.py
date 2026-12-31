"""SQLite-backed session KV and long-term graph memory."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

from .embeddings import cosine, dense_embed, split_tokens
from .provenance import git_head, is_fresh, sha256_path
from .redact import redact_text

DEFAULT_DENSE_THRESHOLD = 0.66
DEFAULT_HYBRID_THRESHOLD = 0.60


def workspace_db_path(workspace_root: str | Path, db_path: str | Path | None = None) -> Path:
    if db_path:
        return Path(db_path).expanduser()
    root = Path(workspace_root).expanduser().resolve()
    digest = hashlib.sha256(str(root).encode()).hexdigest()[:16]
    path = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "agmem"
    path.mkdir(parents=True, exist_ok=True)
    return path / f"{root.name}-{digest}.sqlite3"


class MemoryStore:
    def __init__(
        self,
        *,
        workspace_root: str | Path,
        db_path: str | Path | None = None,
        embed_backend: str = "dense",
        min_dense: float = DEFAULT_DENSE_THRESHOLD,
        min_hybrid: float = DEFAULT_HYBRID_THRESHOLD,
    ) -> None:
        self.workspace_root = str(Path(workspace_root).expanduser().resolve())
        self.db_path = workspace_db_path(self.workspace_root, db_path)
        self.embed_backend = embed_backend
        self.min_dense = min_dense
        self.min_hybrid = min_hybrid
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._schema()

    def __enter__(self) -> "MemoryStore":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def _schema(self) -> None:
        with self.lock:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS session_kv (
                    session_id TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    redacted INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    PRIMARY KEY(session_id, key)
                );
                CREATE TABLE IF NOT EXISTS nodes (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    type TEXT NOT NULL,
                    label TEXT NOT NULL,
                    content TEXT NOT NULL,
                    embedding TEXT NOT NULL,
                    source_path TEXT,
                    sha256 TEXT,
                    git_commit TEXT,
                    created_at REAL NOT NULL,
                    ttl_s REAL,
                    redacted INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS edges (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    target TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    weight REAL NOT NULL DEFAULT 1.0,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_nodes_session ON nodes(session_id);
                CREATE INDEX IF NOT EXISTS idx_edges_session ON edges(session_id);
                CREATE VIRTUAL TABLE IF NOT EXISTS nodes_fts USING fts5(
                    label, content, tokenize='unicode61'
                );
                """
            )
            self.conn.commit()

    def set(self, session_id: str, key: str, value: str) -> dict[str, Any]:
        redacted, findings = redact_text(value)
        with self.lock:
            self.conn.execute(
                "INSERT INTO session_kv(session_id,key,value,redacted,created_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(session_id,key) DO UPDATE SET value=excluded.value,redacted=excluded.redacted,created_at=excluded.created_at",
                (session_id, key, redacted, 1 if findings else 0, time.time()),
            )
            self.conn.commit()
        return {"session_id": session_id, "key": key, "redacted": bool(findings), "findings": findings}

    def set_many(self, session_id: str, items: list[dict[str, str]]) -> dict[str, Any]:
        with self.lock:
            for item in items:
                self.set(session_id, item["key"], item["value"])
        return {"session_id": session_id, "count": len(items)}

    def peek(self, session_id: str, key: str) -> dict[str, Any]:
        with self.lock:
            row = self.conn.execute(
                "SELECT value,redacted FROM session_kv WHERE session_id=? AND key=?",
                (session_id, key),
            ).fetchone()
        if not row:
            return {"source": "miss", "value": None}
        return {"source": "hit", "value": row["value"], "redacted": bool(row["redacted"])}

    def peek_many(self, session_id: str, keys: list[str]) -> dict[str, Any]:
        return {"session_id": session_id, "results": [self.peek(session_id, key) for key in keys]}

    def invalidate(self, session_id: str, key: str) -> dict[str, Any]:
        with self.lock:
            cur = self.conn.execute(
                "DELETE FROM session_kv WHERE session_id=? AND key=?", (session_id, key)
            )
            self.conn.commit()
        return {"deleted": cur.rowcount}

    def flush(self, session_id: str) -> dict[str, Any]:
        with self.lock:
            cur = self.conn.execute("DELETE FROM session_kv WHERE session_id=?", (session_id,))
            self.conn.commit()
        return {"session_id": session_id, "deleted": cur.rowcount}

    def upsert_node(
        self,
        session_id: str,
        node_type: str,
        label: str,
        content: str,
        source_path: str | None = None,
        sha256: str | None = None,
        git_commit: str | None = None,
        ttl_s: float | None = None,
    ) -> dict[str, Any]:
        redacted, findings = redact_text(content)
        if source_path:
            source_path = str(Path(source_path).expanduser())
            sha256 = sha256_path(source_path)
        if git_commit is None:
            git_commit = git_head(self.workspace_root)
        node_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"agmem:{session_id}:{label}:{node_type}"))
        embedding = dense_embed(redacted, self.embed_backend)
        now = time.time()
        with self.lock:
            self.conn.execute(
                "INSERT INTO nodes(id,session_id,type,label,content,embedding,source_path,sha256,git_commit,created_at,ttl_s,redacted) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET content=excluded.content,embedding=excluded.embedding,"
                "source_path=excluded.source_path,sha256=excluded.sha256,git_commit=excluded.git_commit,"
                "created_at=excluded.created_at,ttl_s=excluded.ttl_s,redacted=excluded.redacted",
                (node_id, session_id, node_type, label, redacted, json.dumps(embedding),
                 source_path, sha256, git_commit, now, ttl_s, 1 if findings else 0),
            )
            self.conn.execute("INSERT INTO nodes_fts(rowid,label,content) VALUES((SELECT rowid FROM nodes WHERE id=?),?,?)",
                              (node_id, label, redacted))
            self.conn.commit()
        return {"id": node_id, "label": label, "redacted": bool(findings), "findings": findings}

    def link_nodes(self, session_id: str, source: str, target: str, relation: str, weight: float = 1.0) -> dict[str, Any]:
        edge_id = str(uuid.uuid4())
        with self.lock:
            self.conn.execute(
                "INSERT INTO edges(id,session_id,source,target,relation,weight,created_at) VALUES(?,?,?,?,?,?,?)",
                (edge_id, session_id, source, target, relation, weight, time.time()),
            )
            self.conn.commit()
        return {"id": edge_id, "source": source, "target": target, "relation": relation}

    def _fresh_rows(self, session_id: str) -> list[sqlite3.Row]:
        rows = self.conn.execute("SELECT * FROM nodes WHERE session_id=?", (session_id,)).fetchall()
        fresh = []
        with self.lock:
            for row in rows:
                ok, reason = is_fresh(
                    source_path=row["source_path"],
                    sha256=row["sha256"],
                    git_commit=row["git_commit"],
                    created_at=row["created_at"],
                    ttl_s=row["ttl_s"],
                    workspace_root=self.workspace_root,
                )
                if ok:
                    fresh.append(row)
                else:
                    self.conn.execute("DELETE FROM nodes WHERE id=?", (row["id"],))
            self.conn.commit()
        return fresh

    def _fts_query(self, query: str) -> str:
        tokens = split_tokens(query)
        return " OR ".join(f'"{token}"' for token in tokens if token)

    def search_memory(self, session_id: str, query: str, top_k: int = 5,
                      include_neighbors: bool = False) -> dict[str, Any]:
        q_embed = dense_embed(query, self.embed_backend)
        with self.lock:
            rows = self._fresh_rows(session_id)
        exact = []
        fts = self._fts_query(query)
        if fts:
            with self.lock:
                try:
                    exact = self.conn.execute(
                        "SELECT rowid,bm25(nodes_fts) AS rank FROM nodes_fts "
                        "WHERE nodes_fts MATCH ? ORDER BY rank LIMIT ?",
                        (fts, max(top_k * 3, 20)),
                    ).fetchall()
                except sqlite3.Error:
                    exact = []
        fts_positions = {row["rowid"]: i for i, row in enumerate(exact)}

        dense = []
        for row in rows:
            vec = json.loads(row["embedding"])
            score = cosine(q_embed, vec)
            dense.append((row, score))
        dense.sort(key=lambda pair: pair[1], reverse=True)
        dense_positions = {row["id"]: i for i, (row, _) in enumerate(dense)}

        combined = []
        node_by_id = {row["id"]: row for row in rows}
        for row in rows:
            row_number = None
            rrf = 0.0
            bm25 = 0.0
            try:
                row_number = row["id"]
                dense_pos = dense_positions[row["id"]] + 1
                rrf += 1.0 / (60.0 + dense_pos)
            except KeyError:
                pass
            dense_score = next((score for r, score in dense if r["id"] == row["id"]), 0.0)
            for pos, frow in enumerate(exact):
                node = self.conn.execute("SELECT id FROM nodes WHERE rowid=?", (frow["rowid"],)).fetchone()
                if node and node["id"] == row["id"]:
                    rrf += 1.0 / (60.0 + pos + 1)
                    bm25 = max(bm25, 1.0)
            combined.append({"row": row, "dense": dense_score, "rrf": rrf, "bm25": bm25})
        combined.sort(key=lambda x: (x["dense"], x["rrf"]), reverse=True)

        results = []
        for item in combined[:top_k]:
            row = item["row"]
            score = item["dense"]
            hybrid_score = score * 0.7 + item["bm25"] * 0.3
            if score < self.min_dense and hybrid_score < self.min_hybrid:
                continue
            results.append({
                "id": row["id"],
                "type": row["type"],
                "label": row["label"],
                "content": row["content"],
                "dense_cosine": round(score, 6),
                "rrf": round(item["rrf"], 6),
                "match": "dense" if score >= self.min_dense else "hybrid",
            })
        return {"source": "hit" if results else "miss", "results": results}

    def traverse_graph(self, session_id: str, node_id: str, max_depth: int = 2) -> dict[str, Any]:
        with self.lock:
            edges = self.conn.execute(
                "SELECT * FROM edges WHERE session_id=? AND (source=? OR target=?)",
                (session_id, node_id, node_id),
            ).fetchall()
            nodes = self.conn.execute(
                "SELECT id,label,type,content FROM nodes WHERE session_id=?", (session_id,)
            ).fetchall()
        node_map = {row["id"]: dict(row) for row in nodes}
        return {"node": node_map.get(node_id), "edges": [dict(row) for row in edges]}

    def resolve_context(self, session_id: str, query: str) -> dict[str, Any]:
        search = self.search_memory(session_id, query, top_k=1)
        if search["source"] == "miss":
            return {"source": "miss", "value": None}
        result = search["results"][0]
        return {"source": "long_term", "match": result["match"], "value": result["content"], "node": result}

    def promote_to_long_term(self, session_id: str, key: str) -> dict[str, Any]:
        hit = self.peek(session_id, key)
        if hit["source"] == "miss":
            return {"promoted": False}
        return self.upsert_node(session_id, "note", key, hit["value"])

    def prune_memory(self, session_id: str) -> dict[str, Any]:
        before = len(self._fresh_rows(session_id))
        with self.lock:
            stale = self.conn.execute("SELECT COUNT(*) AS c FROM nodes WHERE session_id=?", (session_id,)).fetchone()["c"]
        return {"session_id": session_id, "fresh_nodes": before, "nodes_remaining": stale}

    def memory_status(self, session_id: str) -> dict[str, Any]:
        with self.lock:
            kv = self.conn.execute("SELECT COUNT(*) FROM session_kv WHERE session_id=?", (session_id,)).fetchone()[0]
            nodes = self.conn.execute("SELECT COUNT(*) FROM nodes WHERE session_id=?", (session_id,)).fetchone()[0]
            edges = self.conn.execute("SELECT COUNT(*) FROM edges WHERE session_id=?", (session_id,)).fetchone()[0]
        return {"session_id": session_id, "short_term_slots": kv, "nodes": nodes, "edges": edges,
                "db_path": str(self.db_path)}
