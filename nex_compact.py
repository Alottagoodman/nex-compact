"""nex-compact: Pure RCTI v3.0 orchestrator shell (<=150 LOC)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import nex_compact_components as _comp
from nex_init.router import install_parent_proxy

__version__ = "0.1.0"


def evaluate_gate(
    *,
    turn: int,
    max_turns: int,
    cur_ctx_tokens: int,
    last_compact_turn: int,
    turn_output_items: Sequence[Any],
    config: Optional[Any] = None,
) -> Any:
    """Evaluate Rule 1 trigger, cooldown, headroom, and same-turn server-compaction collision."""
    cfg = config if config is not None else _comp.CompactionConfig()
    return _comp.check_compact_gate(
        turn=turn,
        max_turns=max_turns,
        cur_ctx_tokens=cur_ctx_tokens,
        last_compact_turn=last_compact_turn,
        turn_output_items=turn_output_items,
        config=cfg,
    )


def prepare_compaction_input(
    history_items: Sequence[Any],
    *,
    exclude_call_ids: Optional[Sequence[str]] = None,
    force_compact_all: bool = False,
) -> List[Dict[str, Any]]:
    """Apply Rule 3 whitelist, orphan call_id pruning, and metadata stripping."""
    return _comp.sanitize_cloned_items(
        history_items,
        exclude_call_ids=set(exclude_call_ids or ()),
        flip_user_to_assistant=force_compact_all,
    )


def assemble_turn_frame(
    *,
    compaction_items: Sequence[Dict[str, Any]],
    restored_tools: Sequence[Dict[str, Any]],
    anchor_text: str,
    explicit_breakpoint: bool = False,
    breakpoint_ttl: str = "30m",
) -> List[Dict[str, Any]]:
    """Build strict Turn N+1 KV-cache-safe frame: [*blobs, additional_tools, user_anchor]."""
    frame = _comp.build_post_compact_frame(
        compaction_items=compaction_items,
        restored_tools=restored_tools,
        anchor_text=anchor_text,
        explicit_breakpoint=explicit_breakpoint,
        breakpoint_ttl=breakpoint_ttl,
    )
    _comp.validate_post_compact_frame(frame)
    return frame


def create_session(
    *,
    model: str,
    cache_key: str,
    config: Optional[Any] = None,
) -> Any:
    """Instantiate a stateful Rule 1-4 CompactSession with mutable Pin-GC & tombstoning."""
    cfg = config if config is not None else _comp.CompactionConfig()
    return _comp.CompactSession(model=model, cache_key=cache_key, config=cfg)


__getattr__, __dir__, __all__ = install_parent_proxy(globals(), __file__, __name__)
