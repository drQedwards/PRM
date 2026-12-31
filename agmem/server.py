"""Stdio JSON-RPC MCP server for agmem."""
from __future__ import annotations

import json
import os
import sys
import threading
from typing import Any

from .store import MemoryStore


TOOLS = (
    "peek", "peek_many", "set", "set_many", "invalidate", "flush",
    "upsert_node", "link_nodes", "search_memory", "traverse_graph",
    "resolve_context", "promote_to_long_term", "prune_memory", "memory_status",
)


class AgmemServer:
    def __init__(self) -> None:
        workspace = os.environ.get("AGMEM_WORKSPACE", os.getcwd())
        db_path = os.environ.get("AGMEM_DB_PATH")
        backend = os.environ.get("AGMEM_EMBED_BACKEND", "dense")
        self.store = MemoryStore(workspace_root=workspace, db_path=db_path, embed_backend=backend)
        self.lock = threading.RLock()

    def tool_definitions(self) -> list[dict[str, Any]]:
        properties = {
            "peek": {"session_id": "string", "key": "string"},
            "peek_many": {"session_id": "string", "keys": "array"},
            "set": {"session_id": "string", "key": "string", "value": "string"},
            "set_many": {"session_id": "string", "items": "array"},
            "invalidate": {"session_id": "string", "key": "string"},
            "flush": {"session_id": "string"},
            "upsert_node": {"session_id": "string", "type": "string", "label": "string", "content": "string",
                            "source_path": "string", "ttl_s": "number"},
            "link_nodes": {"session_id": "string", "source": "string", "target": "string", "relation": "string"},
            "search_memory": {"session_id": "string", "query": "string", "top_k": "number",
                              "include_neighbors": "boolean"},
            "traverse_graph": {"session_id": "string", "node_id": "string", "max_depth": "number"},
            "resolve_context": {"session_id": "string", "query": "string"},
            "promote_to_long_term": {"session_id": "string", "key": "string"},
            "prune_memory": {"session_id": "string"},
            "memory_status": {"session_id": "string"},
        }
        return [{"name": name, "description": f"agmem {name}", "inputSchema":
                 {"type": "object", "properties": {k: {"type": v} for k, v in properties[name].items()},
                  "required": list(properties[name])[:1]}}
                for name in TOOLS]

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in TOOLS:
            raise KeyError(name)
        with self.lock:
            if name == "peek":
                return self.store.peek(arguments["session_id"], arguments["key"])
            if name == "peek_many":
                return self.store.peek_many(arguments["session_id"], arguments["keys"])
            if name == "set":
                return self.store.set(arguments["session_id"], arguments["key"], arguments["value"])
            if name == "set_many":
                return self.store.set_many(arguments["session_id"], arguments["items"])
            if name == "invalidate":
                return self.store.invalidate(arguments["session_id"], arguments["key"])
            if name == "flush":
                return self.store.flush(arguments["session_id"])
            if name == "upsert_node":
                return self.store.upsert_node(arguments["session_id"], arguments["type"], arguments["label"],
                                              arguments["content"], arguments.get("source_path"),
                                              arguments.get("sha256"), arguments.get("git_commit"), arguments.get("ttl_s"))
            if name == "link_nodes":
                return self.store.link_nodes(arguments["session_id"], arguments["source"], arguments["target"],
                                             arguments["relation"], arguments.get("weight", 1.0))
            if name == "search_memory":
                return self.store.search_memory(arguments["session_id"], arguments["query"],
                                                arguments.get("top_k", 5), arguments.get("include_neighbors", False))
            if name == "traverse_graph":
                return self.store.traverse_graph(arguments["session_id"], arguments["node_id"],
                                                 arguments.get("max_depth", 2))
            if name == "resolve_context":
                return self.store.resolve_context(arguments["session_id"], arguments["query"])
            if name == "promote_to_long_term":
                return self.store.promote_to_long_term(arguments["session_id"], arguments["key"])
            if name == "prune_memory":
                return self.store.prune_memory(arguments["session_id"])
            return self.store.memory_status(arguments["session_id"])


def _response(request: dict[str, Any], result: Any = None, error: Any = None) -> dict[str, Any]:
    response: dict[str, Any] = {"jsonrpc": "2.0", "id": request.get("id")}
    if error is not None:
        response["error"] = {"code": -32603, "message": str(error)}
    else:
        response["result"] = result
    return response


def main() -> int:
    server = AgmemServer()
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            method = request.get("method")
            params = request.get("params") or {}
            if method == "initialize":
                result = {"protocolVersion": "2024-11-05", "serverInfo":
                          {"name": "agmem-mcp", "version": "2.0.0"},
                          "capabilities": {"tools": {}}}
            elif method == "notifications/initialized":
                continue
            elif method == "tools/list":
                result = {"tools": server.tool_definitions()}
            elif method == "tools/call":
                result = {"content": [{"type": "text", "text": json.dumps(
                    server.call_tool(params["name"], params.get("arguments", {}))
                )}]}
            else:
                raise KeyError(method)
            sys.stdout.write(json.dumps(_response(request, result)) + "\n")
            sys.stdout.flush()
        except Exception as exc:
            sys.stdout.write(json.dumps(_response(request, error=exc)) + "\n")
            sys.stdout.flush()
    server.store.close()
    return 0
