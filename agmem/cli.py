"""Command-line entry points for agmem."""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


def doctor() -> int:
    print("agmem v2")
    print(f"sqlite: {sqlite3.sqlite_version}")
    try:
        import fastembed
        print("dense embeddings: fastembed available")
    except Exception:
        print("dense embeddings: fallback hash backend")
    try:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE VIRTUAL TABLE test_fts USING fts5(text)")
        print("fts5: available")
    except sqlite3.Error as exc:
        print(f"fts5: unavailable ({exc})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="agmem")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("doctor")
    sub.add_parser("mcp")
    args = parser.parse_args()
    if args.command == "mcp":
        from .server import main as server_main
        return server_main()
    return doctor()
