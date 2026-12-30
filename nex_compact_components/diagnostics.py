"""Zero-noise cold-path forensic telemetry and cryptographic hashing primitives."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from typing import Any

try:
    import blake3 as _blake3_mod  # type: ignore[import-not-found]
except ImportError:
    _blake3_mod = None

_SECRET_RE = re.compile(r"(sk-[A-Za-z0-9_\-]{12,}|NEX1\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)")


def scrub_secrets(text: str) -> str:
    return _SECRET_RE.sub("<REDACTED>", text)


def emit_fail(unit: str, op: str, err: BaseException | str, expect: str, got: Any, ctx: str = "") -> str:
    err_s = f"{type(err).__name__}:{err}" if isinstance(err, BaseException) else str(err)
    got_s = scrub_secrets(str(got))[:120]
    line = (
        f"[FAIL:{unit}:{op}] err={scrub_secrets(err_s)[:120]} "
        f"expect={expect[:80]} got={got_s} ctx={scrub_secrets(ctx)[:80]}"
    )
    print(line, file=sys.stderr, flush=True)
    return line


def trace_enabled() -> bool:
    return os.environ.get("NEX_TRACE", "0") == "1"


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def has_native_blake3() -> bool:
    return _blake3_mod is not None


def receipt_hash_prefix(kind: str = "cmp") -> str:
    alg = "b3" if _blake3_mod is not None else "b2"
    return f"v2:{alg}:{kind}:"


def blake3_strict_hex(data: bytes | str, n_chars: int = 32) -> str:
    if _blake3_mod is None:
        raise RuntimeError(
            "Native blake3 is required for v2:b3: digests; install 'nex-compact[fast]' or 'nex-compact-rs'."
        )
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return _blake3_mod.blake3(raw).hexdigest()[:n_chars]


def blake3_hex(data: bytes | str, n_chars: int = 32) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    if _blake3_mod is not None:
        return _blake3_mod.blake3(raw).hexdigest()[:n_chars]
    return hashlib.blake2b(raw, digest_size=32).hexdigest()[:n_chars]


def sha256_hex(data: bytes | str, n_chars: int = 64) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()[:n_chars]


def get_field(obj: Any, key: str, default: Any = None) -> Any:
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)
