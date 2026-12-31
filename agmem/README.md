# agmem v2

Antigravity Memory v2 (`agmem`) is a local memory layer for Antigravity: a
durable SQLite working memory and long-term graph with hybrid retrieval,
provenance, and secret redaction. It is separate from the existing
`rwml-memory-mcp` / `pmll-memory-mcp` tools.

## Install

```bash
cd agmem
python -m venv .venv
.venv/bin/pip install -e .
# Optional local dense embeddings:
.venv/bin/pip install -e '.[dense]'
```

Run `agmem doctor` to check SQLite FTS5 and embedding support. Start the MCP
stdio server with `agmem-mcp`.

This `agmem/` implementation was reimplemented from the attached session
notes because the original Antigravity source package was unavailable.
