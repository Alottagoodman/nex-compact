"""Rule 1 trigger, cooldown, high-watermark collision, model-family & fanout guards."""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from .diagnostics import emit_fail, get_field
from .models import (
    CompactionConfig,
    CompactionGateDecision,
    FanoutTopology,
    GateStatus,
    model_family,
)


def assert_same_model_family(source_model: str, target_model: str) -> str:
    """Fail-closed guard preventing opaque encrypted blob replay across incompatible model families."""
    src_fam = model_family(source_model)
    dst_fam = model_family(target_model)
    if src_fam != dst_fam:
        msg = f"Incompatible compaction model family: src={src_fam} dst={dst_fam}"
        emit_fail("nex_compact.guards", "assert_same_model_family", ValueError(msg), src_fam, dst_fam)
        raise ValueError(msg)
    return src_fam


def has_server_compaction_item(turn_output_items: Sequence[Any]) -> bool:
    """Detect whether server-side context_management already compacted this turn."""
    for item in turn_output_items:
        if get_field(item, "type") == "compaction":
            enc = str(get_field(item, "encrypted_content", "") or "")
            if enc:
                return True
    return False


def check_compact_gate(
    *,
    turn: int,
    max_turns: int,
    cur_ctx_tokens: int,
    last_compact_turn: int,
    turn_output_items: Sequence[Any],
    config: CompactionConfig,
    compactions_done: int = 0,
) -> CompactionGateDecision:
    """Rule 1 deterministic gate: trigger band, cooldown, remaining headroom, & collision suppression."""
    rem_turns = max_turns - turn
    if has_server_compaction_item(turn_output_items):
        return CompactionGateDecision(
            allowed=False,
            status=GateStatus.SERVER_COMPACTED_THIS_TURN,
            should_nudge=False,
            note="Suppressed co-emitted compact_context because server context_management already compacted this turn.",
        )

    if max_turns <= config.short_run_max_turns:
        return CompactionGateDecision(
            allowed=False,
            status=GateStatus.SHORT_RUN_EXEMPT,
            should_nudge=False,
            note=f"Short trajectory exempt from compaction (max_turns={max_turns} <= {config.short_run_max_turns}).",
        )

    gap = turn - last_compact_turn
    should_nudge = (
        compactions_done == 0
        and cur_ctx_tokens >= config.min_ctx_tokens
        and rem_turns >= (config.min_remaining_turns + 1)
    )

    if gap < config.min_turn_gap:
        return CompactionGateDecision(
            allowed=False,
            status=GateStatus.COOLDOWN_SKIPPED,
            should_nudge=False,
            note=f"Blocked by cooldown (gap={gap} < min_turn_gap={config.min_turn_gap}).",
        )

    if cur_ctx_tokens < config.min_ctx_tokens:
        return CompactionGateDecision(
            allowed=False,
            status=GateStatus.COOLDOWN_SKIPPED,
            should_nudge=False,
            note=f"Blocked below token floor (ctx={cur_ctx_tokens} < min={config.min_ctx_tokens}).",
        )

    if rem_turns < config.min_remaining_turns:
        return CompactionGateDecision(
            allowed=False,
            status=GateStatus.COOLDOWN_SKIPPED,
            should_nudge=False,
            note=f"Blocked near terminal turn (rem={rem_turns} < min_rem={config.min_remaining_turns}).",
        )

    return CompactionGateDecision(
        allowed=True,
        status=GateStatus.ALLOW,
        should_nudge=should_nudge,
        note=f"Compaction allowed (ctx={cur_ctx_tokens}, gap={gap}, rem={rem_turns}).",
    )


def build_server_context_management(config: CompactionConfig) -> List[Dict[str, Any]]:
    """Return high-watermark safety-net context_management config (default 32,000 tokens)."""
    return [{"type": "compaction", "compact_threshold": int(config.server_compact_threshold)}]


def enforce_fanout_topology(worker_count: int, requested: FanoutTopology) -> FanoutTopology:
    """Enforce Rule 1 fanout policy: prefer DUAL_PLANE_DECOUPLED for multi-worker synthesis."""
    if worker_count >= 2 and requested == FanoutTopology.SERIAL_RECOMPACTION:
        return FanoutTopology.DUAL_PLANE_DECOUPLED
    return requested


def split_parallel_compact_calls(out_items: Sequence[Any]) -> tuple[List[Any], List[Any]]:
    """Rule 3 parallel-turn ordering: separate sibling tool calls from deferred compact_context calls."""
    siblings: List[Any] = []
    compact_calls: List[Any] = []
    for item in out_items:
        if get_field(item, "type") == "function_call" and str(get_field(item, "name", "")) == "compact_context":
            compact_calls.append(item)
        else:
            siblings.append(item)
    return siblings, compact_calls
