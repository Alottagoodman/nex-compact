"""Rule 3 item sanitization (orphan call_id pruning) & Rule 4 Turn N+1 KV-cache-safe frame builder."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Set

from .diagnostics import emit_fail, get_field

_CALL_TYPES: Set[str] = {"function_call", "custom_tool_call", "tool_search_call"}
_OUT_TYPES: Set[str] = {"function_call_output", "custom_tool_call_output", "tool_search_output"}
_WHITELIST: Set[str] = {"message", "compaction", *_CALL_TYPES, *_OUT_TYPES}
_STRIP_FIELDS: Set[str] = {"id", "created_at", "object", "created_by"}


def _to_plain_dict(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        return dict(item)
    if hasattr(item, "model_dump"):
        return dict(item.model_dump(exclude_none=True))
    out: Dict[str, Any] = {}
    for k in (
        "type", "role", "content", "encrypted_content", "call_id",
        "name", "arguments", "input", "output", "tools", "status",
    ):
        v = get_field(item, k, None)
        if v is not None:
            out[k] = v
    return out


def make_user_message(text: str, *, explicit_breakpoint: bool = False, breakpoint_ttl: str = "30m") -> Dict[str, Any]:
    block: Dict[str, Any] = {"type": "input_text", "text": text}
    if explicit_breakpoint:
        block["prompt_cache_breakpoint"] = {"mode": "explicit", "ttl": breakpoint_ttl}
    return {"type": "message", "role": "user", "content": [block]}


def sanitize_cloned_items(
    items: Sequence[Any],
    *,
    exclude_call_ids: Optional[Set[str]] = None,
    flip_user_to_assistant: bool = False,
) -> List[Dict[str, Any]]:
    """Rule 3 hygiene: whitelist, drop orphan calls/outputs, strip server fields, strict compaction blobs."""
    excl = set(exclude_call_ids or ())
    plain = [_to_plain_dict(it) for it in items]

    called_ids: Set[str] = set()
    answered_ids: Set[str] = set()
    for it in plain:
        itype = str(it.get("type", ""))
        cid = str(it.get("call_id", "") or "")
        if not cid or cid in excl:
            continue
        if itype in _CALL_TYPES:
            called_ids.add(cid)
        elif itype in _OUT_TYPES:
            answered_ids.add(cid)

    paired_ids = called_ids & answered_ids
    cleaned: List[Dict[str, Any]] = []
    for it in plain:
        itype = str(it.get("type", ""))
        if itype == "reasoning":
            enc = str(it.get("encrypted_content", "") or "")
            if not enc:
                continue
            cleaned.append({"type": "reasoning", "encrypted_content": enc})
            continue
        if itype not in _WHITELIST:
            continue
        if itype == "compaction":
            enc = str(it.get("encrypted_content", "") or "")
            if enc:
                cleaned.append({"type": "compaction", "encrypted_content": enc})
            continue
        if itype in _CALL_TYPES or itype in _OUT_TYPES:
            cid = str(it.get("call_id", "") or "")
            if cid not in paired_ids:
                continue
        row = {k: v for k, v in it.items() if k not in _STRIP_FIELDS}
        if itype == "message":
            row.pop("status", None)
            if flip_user_to_assistant and row.get("role") == "user":
                row["role"] = "assistant"
                content = row.get("content")
                if isinstance(content, list):
                    row["content"] = [
                        {**c, "type": "output_text"} if isinstance(c, dict) and c.get("type") == "input_text" else c
                        for c in content
                    ]
        cleaned.append(row)
    return cleaned


def extract_compaction_blobs(compact_response: Any) -> List[Dict[str, Any]]:
    """Extract canonical compaction blob items strictly as {'type': 'compaction', 'encrypted_content': ...}."""
    out_items = get_field(compact_response, "output", []) or []
    blobs: List[Dict[str, Any]] = []
    for it in out_items:
        if get_field(it, "type") == "compaction":
            enc = str(get_field(it, "encrypted_content", "") or "")
            if enc:
                blobs.append({"type": "compaction", "encrypted_content": enc})
    return blobs


def build_post_compact_frame(
    *,
    compaction_items: Sequence[Dict[str, Any]],
    restored_tools: Sequence[Dict[str, Any]],
    anchor_text: str,
    explicit_breakpoint: bool = False,
    breakpoint_ttl: str = "30m",
) -> List[Dict[str, Any]]:
    """Rule 4 strict Turn N+1 wire order: [*compaction_items, additional_tools?, user_anchor]."""
    frame: List[Dict[str, Any]] = []
    for item in compaction_items:
        if item.get("type") == "compaction" and item.get("encrypted_content"):
            frame.append({"type": "compaction", "encrypted_content": str(item["encrypted_content"])})
    if restored_tools:
        frame.append({"type": "additional_tools", "role": "developer", "tools": list(restored_tools)})
    frame.append(
        make_user_message(anchor_text, explicit_breakpoint=explicit_breakpoint, breakpoint_ttl=breakpoint_ttl)
    )
    return frame


def validate_post_compact_frame(frame: Sequence[Dict[str, Any]]) -> bool:
    """Fail-closed verifier ensuring additional_tools NEVER precedes compaction blobs (prevents 0% KV hit)."""
    seen_non_blob = False
    seen_tools = False
    for idx, item in enumerate(frame):
        itype = str(item.get("type", ""))
        if itype == "compaction":
            if seen_non_blob:
                err = ValueError(f"Compaction blob at index {idx} placed after non-blob item (wipes KV prefix cache).")
                emit_fail("nex_compact.hygiene", "validate_post_compact_frame", err, "blobs_first", itype, f"idx={idx}")
                raise err
        elif itype == "additional_tools":
            if seen_tools:
                err = ValueError("Duplicate additional_tools block in Turn N+1 frame.")
                emit_fail("nex_compact.hygiene", "validate_post_compact_frame", err, "single_additional_tools", idx)
                raise err
            seen_non_blob = True
            seen_tools = True
        else:
            seen_non_blob = True
    if not frame or frame[-1].get("type") != "message" or frame[-1].get("role") != "user":
        err = ValueError("Turn N+1 frame must terminate with user Dual-Plane Anchor message.")
        emit_fail("nex_compact.hygiene", "validate_post_compact_frame", err, "trailing_user_anchor", frame[-1] if frame else None)
        raise err
    return True
