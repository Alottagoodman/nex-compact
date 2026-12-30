"""Standalone CLI for nex-compact wire audits, gate evaluation, and pin-GC inspection."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .guards import check_compact_gate
from .hygiene import validate_post_compact_frame
from .models import CompactionConfig
from .pin_ledger import MutablePinLedger, parse_pin_ops


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="nex-compact", description="KV-cache-safe compaction guard & hygiene CLI.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gate-check", help="Evaluate Rule 1 compaction gate.")
    g.add_argument("--turn", type=int, required=True)
    g.add_argument("--max-turns", type=int, required=True)
    g.add_argument("--ctx-tokens", type=int, required=True)
    g.add_argument("--last-compact-turn", type=int, default=-99)

    f = sub.add_parser("audit-frame", help="Validate Turn N+1 JSON wire frame ordering.")
    f.add_argument("path", type=Path)

    p = sub.add_parser("verify-pins", help="Parse PIN_* transitions from a log file and print active state.")
    p.add_argument("path", type=Path)
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd == "gate-check":
        dec = check_compact_gate(
            turn=args.turn,
            max_turns=args.max_turns,
            cur_ctx_tokens=args.ctx_tokens,
            last_compact_turn=args.last_compact_turn,
            turn_output_items=[],
            config=CompactionConfig(),
        )
        print(dec.model_dump_json(indent=2))
        return 0 if dec.allowed else 1
    if args.cmd == "audit-frame":
        frame = json.loads(args.path.read_text(encoding="utf-8"))
        validate_post_compact_frame(frame)
        print(json.dumps({"status": "VALID_KV_ORDER", "items": len(frame)}))
        return 0
    if args.cmd == "verify-pins":
        ledger = MutablePinLedger()
        ledger.apply_ops(parse_pin_ops(args.path.read_text(encoding="utf-8"), epoch=1))
        print(json.dumps({"active": ledger.active, "dropped": ledger.dropped}, indent=2, sort_keys=True))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
