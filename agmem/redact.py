"""Best-effort secret redaction for memory writes."""
from __future__ import annotations

import re
from typing import Iterable


PATTERNS = (
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("openai_anthropic_key", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|sk-ant-[A-Za-z0-9_-]{16,})\b")),
    ("aws_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("google_key", re.compile(r"\bAIza[A-Za-z0-9_-]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]*\.eyJ[A-Za-z0-9_-]*\.[A-Za-z0-9_-]+\b")),
    ("bearer", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")),
    ("url_password", re.compile(r"(://[^:/\s]+:)[^@\s]+(@)")),
    ("pem_private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("assignment", re.compile(r"(?i)\b(password|passwd|api[_-]?key|token|secret)\s*([:=]\s*)[^\s,\"']+")),
)


def redact_text(text: str) -> tuple[str, list[str]]:
    if not isinstance(text, str):
        return str(text), []
    redacted = text
    findings: list[str] = []
    for name, pattern in PATTERNS:
        if pattern.search(redacted):
            findings.append(name)
            if name == "url_password":
                redacted = pattern.sub(r"\1[REDACTED]\2", redacted)
            elif name == "assignment":
                redacted = pattern.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", redacted)
            elif name == "bearer":
                redacted = pattern.sub("Bearer [REDACTED]", redacted)
            elif name == "pem_private_key":
                redacted = pattern.sub("[REDACTED PEM PRIVATE KEY]", redacted)
            else:
                redacted = pattern.sub("[REDACTED]", redacted)
    return redacted, findings
