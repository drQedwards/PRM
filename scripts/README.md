# scripts/

Utility scripts for the PRM / PMLL Memory MCP project.

---

## `rwml_to_copilot_memory.py`

**Purpose**: Bridge between `rwml-memory-mcp`'s in-session KV store and GitHub Copilot's
repository memory system.  After a Copilot Coding Agent task completes and calls the `flush`
tool, this script reads the exported KV snapshot and posts each pair as a Copilot repository
memory via the GitHub REST API.

### Requirements

| Requirement | Details |
|-------------|---------|
| Python | 3.10 + (uses stdlib only — no pip installs needed) |
| `GITHUB_TOKEN` | A GitHub personal-access-token with `repo` scope (or Copilot memory scope) |
| `GITHUB_REPOSITORY` | Target repo in `owner/repo` format |

### Usage examples

```bash
# From a snapshot file
python scripts/rwml_to_copilot_memory.py \
    --snapshot snapshot.json \
    --repo drQedwards/PRM

# From stdin (e.g. piped from flush output)
echo '{"arch": "x86_64", "model": "gpt-4o"}' | \
    python scripts/rwml_to_copilot_memory.py --repo drQedwards/PRM

# Dry-run — prints what would be posted without hitting the API
python scripts/rwml_to_copilot_memory.py \
    --snapshot snapshot.json \
    --repo drQedwards/PRM \
    --dry-run

# Export only specific keys
python scripts/rwml_to_copilot_memory.py \
    --snapshot snapshot.json \
    --repo drQedwards/PRM \
    --keys arch model task_summary

# Skip trivially short / numeric values
python scripts/rwml_to_copilot_memory.py \
    --snapshot snapshot.json \
    --repo drQedwards/PRM \
    --min-importance

# Provide token explicitly (overrides $GITHUB_TOKEN)
python scripts/rwml_to_copilot_memory.py \
    --snapshot snapshot.json \
    --repo drQedwards/PRM \
    --token ghp_xxxxxxxxxxxx
```

### CLI reference

| Flag | Default | Description |
|------|---------|-------------|
| `--snapshot FILE` | stdin | Path to a JSON file containing the KV snapshot (`{"key": "value", ...}`) |
| `--repo OWNER/REPO` | `$GITHUB_REPOSITORY` | Target GitHub repository |
| `--token TOKEN` | `$GITHUB_TOKEN` | GitHub auth token |
| `--keys KEY [KEY ...]` | all keys | Explicit list of keys to export |
| `--min-importance` | off | Heuristic filter: skip values shorter than 20 chars or purely numeric |
| `--dry-run` | off | Print payloads without calling the API |

---

## Full Integration Flow

```
Agent task start
  └── Copilot Coding Agent loads rwml-memory-mcp (via .github/copilot/mcp.json)
        └── agent calls init → peek → set → ... → flush
              └── run: python scripts/rwml_to_copilot_memory.py \
                            --snapshot snapshot.json \
                            --repo owner/repo
                    └── GitHub Copilot Memory updated ✓
```

### Step-by-step

1. **Task start** — Copilot Coding Agent boots and reads `.github/copilot/mcp.json`, which
   starts the `rwml-memory-mcp` stdio server via `npx rwml-memory-mcp`.

2. **`init`** — Agent calls `init(session_id)` to allocate a 256-slot PMLL memory silo for
   the current task session.

3. **`peek` / `set` loop** — Before each expensive operation (API call, file read, computation),
   the agent calls `peek(session_id, key)`. On a cache miss it performs the operation, then
   `set(session_id, key, result)` to cache it for the rest of the task.

4. **`flush`** — At task completion the agent calls `flush(session_id)`.  The server returns
   `{"status": "flushed", "cleared_count": N}`.  Before clearing, save the session snapshot to
   a JSON file (see the server's `_slots` dict in `mcp/rwml_memory_mcp/kv_store.py`).

5. **Bridge script** — Run `rwml_to_copilot_memory.py` with the snapshot to promote important
   KV pairs to durable GitHub Copilot repository memories, so they survive across future
   agent sessions.
