"""Rule 2 mutable state register (PIN_SET/OVERWRITE/REVERT/DROP GC) & tombstoned fingerprint ledger."""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .models import PinOp, PinOpKind

_PIN_SET_RE = re.compile(r"\bPIN_SET\s+([A-Za-z0-9_.:/-]+)=([^\s|()]+)")
_PIN_OVERWRITE_RE = re.compile(
    r"\bPIN_OVERWRITE\s+([A-Za-z0-9_.:/-]+)=([^\s|()]+)(?:\s*\(SUPERSEDES=([^)]+)\))?"
)
_PIN_REVERT_RE = re.compile(
    r"\bPIN_REVERT\s+([A-Za-z0-9_.:/-]+)=([^\s|()]+)(?:\s*\(SUPERSEDES=([^)]+)\))?"
)
_PIN_DROP_RE = re.compile(r"\bPIN_DROP\s+([A-Za-z0-9_.:/-]+)")


def parse_pin_ops(text: str, epoch: int) -> List[PinOp]:
    """Deterministically parse ordered mutable state transitions from text/log streams."""
    found: List[Tuple[int, PinOp]] = []
    for m in _PIN_SET_RE.finditer(text):
        found.append((m.start(), PinOp(kind=PinOpKind.PIN_SET, key=m.group(1), value=m.group(2), supersedes=None, epoch=epoch)))
    for m in _PIN_OVERWRITE_RE.finditer(text):
        found.append((m.start(), PinOp(kind=PinOpKind.PIN_OVERWRITE, key=m.group(1), value=m.group(2), supersedes=m.group(3), epoch=epoch)))
    for m in _PIN_REVERT_RE.finditer(text):
        found.append((m.start(), PinOp(kind=PinOpKind.PIN_REVERT, key=m.group(1), value=m.group(2), supersedes=m.group(3), epoch=epoch)))
    for m in _PIN_DROP_RE.finditer(text):
        found.append((m.start(), PinOp(kind=PinOpKind.PIN_DROP, key=m.group(1), value="", supersedes=None, epoch=epoch)))
    found.sort(key=lambda pair: pair[0])
    return [op for _, op in found]


class MutablePinLedger:
    """Deterministic active-set register with GC tracking, FIFO-bounded pins, and anti-spiral tombstones."""

    def __init__(self, max_pinned_facts: int = 24) -> None:
        self.max_pinned_facts = max_pinned_facts
        self.active: Dict[str, str] = {}
        self.dropped: Dict[str, int] = {}
        self.history: Dict[str, List[str]] = {}
        self.pinned_facts: List[str] = []
        self.tombstoned_fps: List[str] = []

    def apply_ops(self, ops: Iterable[PinOp]) -> None:
        for op in ops:
            if op.kind == PinOpKind.PIN_SET:
                self.dropped.pop(op.key, None)
                self.active[op.key] = op.value
                self.history.setdefault(op.key, []).append(f"ep{op.epoch:02d}:SET={op.value}")
            elif op.kind in (PinOpKind.PIN_OVERWRITE, PinOpKind.PIN_REVERT):
                self.dropped.pop(op.key, None)
                self.active[op.key] = op.value
                self.history.setdefault(op.key, []).append(f"ep{op.epoch:02d}:{op.kind.value}={op.value}")
            elif op.kind == PinOpKind.PIN_DROP:
                self.active.pop(op.key, None)
                self.dropped[op.key] = op.epoch
                self.history.setdefault(op.key, []).append(f"ep{op.epoch:02d}:DROP")

    def merge_pinned_facts(self, new_pins: Iterable[str]) -> List[str]:
        """Rule 2 invariant: merge & deduplicate prior_pins + new_pins with bounded FIFO cap."""
        merged: List[str] = []
        seen: Set[str] = set()
        for raw in [*self.pinned_facts, *new_pins]:
            clean = raw.strip()
            if not clean or clean in seen:
                continue
            seen.add(clean)
            merged.append(clean)
        if len(merged) > self.max_pinned_facts:
            merged = merged[-self.max_pinned_facts :]
        self.pinned_facts = merged
        return list(self.pinned_facts)

    def tombstone_fingerprint(self, fp: str) -> bool:
        """Record failed strategy fingerprint; returns True if already seen (anti-spiral hit)."""
        if fp in self.tombstoned_fps:
            return True
        self.tombstoned_fps.append(fp)
        return False

    def render_anchor_block(self, stage_symbols: Optional[List[str]] = None, proof_ids: Optional[List[str]] = None) -> str:
        """Render compact deterministic Dual-Plane Anchor section for Turn N+1 injection."""
        lines = ["### DETERMINISTIC DUAL-PLANE ANCHOR"]
        if self.active:
            lines.append("ACTIVE_REGISTER:")
            for k in sorted(self.active):
                lines.append(f"  - {k}={self.active[k]}")
        if self.dropped:
            lines.append(f"GC_DROPPED_KEYS: {', '.join(sorted(self.dropped))}")
        if self.pinned_facts:
            lines.append("PINNED_FACTS:")
            for p in self.pinned_facts:
                lines.append(f"  * {p}")
        if stage_symbols:
            lines.append(f"STAGE_SYMBOLS: {', '.join(stage_symbols[:40])}")
        if proof_ids:
            lines.append(f"PROOF_RECEIPTS: {', '.join(proof_ids[:20])}")
        if self.tombstoned_fps:
            lines.append(f"TOMBSTONED_FPS: {', '.join(self.tombstoned_fps[-16:])}")
        return "\n".join(lines)
