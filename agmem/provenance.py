"""Freshness and provenance helpers."""
from __future__ import annotations

import hashlib
import subprocess
import time
from pathlib import Path


def sha256_path(path: str | Path | None) -> str | None:
    if not path:
        return None
    p = Path(path).expanduser()
    if not p.is_file():
        return None
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git_head(workspace_root: str | Path | None) -> str | None:
    if not workspace_root:
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(workspace_root), "rev-parse", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
        return proc.stdout.strip() if proc.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def is_fresh(
    *,
    source_path: str | None,
    sha256: str | None,
    git_commit: str | None,
    created_at: float,
    ttl_s: float | None,
    workspace_root: str | Path,
) -> tuple[bool, str | None]:
    now = time.time()
    if ttl_s is not None and now - created_at > ttl_s:
        return False, "ttl_expired"
    if source_path:
        current = sha256_path(source_path)
        if current is None:
            return False, "source_missing"
        if sha256 and current != sha256:
            return False, "source_changed"
    if git_commit:
        current = git_head(workspace_root)
        if current and current != git_commit:
            return False, "head_changed"
    return True, None
