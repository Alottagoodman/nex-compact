"""Strict DPv2-IS models and runtime config for nex-compact."""
from __future__ import annotations

from enum import Enum
from typing import Dict, List, Union

from pydantic import BaseModel, ConfigDict, Field


class _StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        validate_assignment=True,
        json_schema_extra={"additionalProperties": False},
    )


class PhaseBoundary(str, Enum):
    RECON_COMPLETE = "RECON_COMPLETE"
    INGEST_COMPLETE = "INGEST_COMPLETE"
    PRE_SYNTHESIS = "PRE_SYNTHESIS"
    POST_REPAIR = "POST_REPAIR"
    TERMINAL_BRANCH = "TERMINAL_BRANCH"


class PinOpKind(str, Enum):
    PIN_SET = "PIN_SET"
    PIN_OVERWRITE = "PIN_OVERWRITE"
    PIN_REVERT = "PIN_REVERT"
    PIN_DROP = "PIN_DROP"


class FanoutTopology(str, Enum):
    DUAL_PLANE_DECOUPLED = "DUAL_PLANE_DECOUPLED"
    SERIAL_RECOMPACTION = "SERIAL_RECOMPACTION"


class GateStatus(str, Enum):
    ALLOW = "ALLOW"
    COOLDOWN_SKIPPED = "COOLDOWN_SKIPPED"
    SERVER_COMPACTED_THIS_TURN = "SERVER_COMPACTED_THIS_TURN"
    SHORT_RUN_EXEMPT = "SHORT_RUN_EXEMPT"


class CompactionToolInput(_StrictModel):
    reason: str = Field(..., min_length=16, max_length=512, description="Phase-boundary justification confirming current batch is complete.", json_schema_extra={"example": "All four audit corpus slices read and verified; ready for phase compaction."})
    phase_boundary: PhaseBoundary = Field(..., description="Completed workflow phase boundary triggering compaction.", json_schema_extra={"example": "INGEST_COMPLETE"})
    pinned_facts: List[str] = Field(..., min_length=0, max_length=32, description="Verbatim scalars, canary tags, and constraints to preserve across compaction.", json_schema_extra={"example": ["CANARY_SUM=HEX_918273"]})
    preserve_instructions: str = Field(..., min_length=16, max_length=2048, description="Active invariant instructions forwarded to responses.compact endpoint.", json_schema_extra={"example": "Preserve all pinned verbatim scalars and symbol constraints."})
    force_compact_all: bool = Field(..., description="Set True only on terminal branch return or emergency >24k bloat.", json_schema_extra={"example": False})


class PinOp(_StrictModel):
    kind: PinOpKind = Field(..., description="Mutable state register operation kind.", json_schema_extra={"example": "PIN_SET"})
    key: str = Field(..., pattern=r"^[A-Za-z0-9_.:/-]{1,96}$", description="Canonical key identifier inside the active state register.", json_schema_extra={"example": "CANARY_LEDGER_SUM"})
    value: str = Field(..., min_length=0, max_length=1024, description="Exact verbatim value for SET/OVERWRITE/REVERT or empty on DROP.", json_schema_extra={"example": "HEX_SUM_918273"})
    supersedes: Union[str, None] = Field(..., description="Prior value superseded by OVERWRITE/REVERT or null if unset.", json_schema_extra={"example": None})
    epoch: int = Field(..., ge=0, le=1000000, description="Monotonic compaction epoch where this state transition occurred.", json_schema_extra={"example": 1})


class CompactionGateDecision(_StrictModel):
    allowed: bool = Field(..., description="Whether autonomous compaction is permitted on this turn.", json_schema_extra={"example": True})
    status: GateStatus = Field(..., description="Deterministic Rule 1 gate verdict code.", json_schema_extra={"example": "ALLOW"})
    should_nudge: bool = Field(..., description="True when budget nudge should be appended to tool output.", json_schema_extra={"example": False})
    note: str = Field(..., min_length=8, max_length=256, description="Structured diagnostic explanation for the gate decision.", json_schema_extra={"example": "Gate open at phase boundary with sufficient remaining turns."})


class CompactionReceipt(_StrictModel):
    receipt_id: str = Field(..., pattern=r"^v2:b[23]:cmp:[0-9a-f]{32}$", description="Domain-separated BLAKE3 (b3) or fallback BLAKE2b (b2) receipt id.", json_schema_extra={"example": "v2:b3:cmp:0123456789abcdef0123456789abcdef"})
    model_family: str = Field(..., min_length=2, max_length=64, description="Canonical OpenAI model family owning the encrypted blob.", json_schema_extra={"example": "gpt-6-luna"})
    epoch: int = Field(..., ge=0, le=1000000, description="Monotonic compaction hop number for this session.", json_schema_extra={"example": 1})
    blob_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$", description="SHA-256 digest of concatenated encrypted_content blobs.", json_schema_extra={"example": "a" * 64})
    blob_chars: int = Field(..., ge=0, le=10000000, description="Total character length of encrypted compaction blobs.", json_schema_extra={"example": 8204})
    active_pin_count: int = Field(..., ge=0, le=100000, description="Count of active non-dropped verbatim scalars preserved.", json_schema_extra={"example": 6})
    dropped_pin_count: int = Field(..., ge=0, le=100000, description="Cumulative count of garbage-collected dropped keys.", json_schema_extra={"example": 7})
    conserved: bool = Field(..., description="True iff every active scalar survived with zero ghost leaks.", json_schema_extra={"example": True})


class CompactionConfig(BaseModel):
    """Runtime configuration with empirically verified Rule 1-4 defaults."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    min_ctx_tokens: int = Field(default=9_000, ge=1_000, le=200_000)
    min_turn_gap: int = Field(default=3, ge=1, le=50)
    min_remaining_turns: int = Field(default=3, ge=1, le=50)
    short_run_max_turns: int = Field(default=4, ge=1, le=20)
    server_compact_threshold: int = Field(default=32_000, ge=12_000, le=500_000)
    max_pinned_facts: int = Field(default=24, ge=4, le=512)
    cache_mode: str = Field(default="implicit", pattern=r"^(implicit|explicit)$")
    fanout_topology: FanoutTopology = Field(default=FanoutTopology.DUAL_PLANE_DECOUPLED)


def model_family(model_name: str) -> str:
    clean = model_name.strip().lower()
    parts = clean.split("-")
    if len(parts) >= 3 and parts[-1].isdigit() and len(parts[-1]) == 4:
        return "-".join(parts[:-1])
    if len(parts) >= 4 and len(parts[-1]) == 2 and parts[-1].isdigit() and parts[-2].isdigit():
        return "-".join(parts[:-3])
    return clean


CompactionToolInput.model_rebuild()
PinOp.model_rebuild()
CompactionGateDecision.model_rebuild()
CompactionReceipt.model_rebuild()
