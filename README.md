# nex-compact ⚡

**Deterministic KV-cache-safe compaction guards, wire hygiene, and mutable `PIN_*` GC ledger for OpenAI Responses API loops.**

![pypi](https://img.shields.io/badge/pypi-v0.1.0-blue)
![license](https://img.shields.io/badge/license-AGPL--3.0--or--later-orange)
![python](https://img.shields.io/badge/python-3.11%2B-brightgreen)
![architecture](https://img.shields.io/badge/architecture-RCTI%20v3.0-purple)
![powered](https://img.shields.io/badge/powered%20by-nex--init-green)
![team](https://img.shields.io/badge/engineered%20by-The%20Trinity-6e3aff)

`nex-compact` is the zero-bloat Open-Core Python foundation for multi-turn OpenAI Responses API compaction (`responses.compact` and `responses.stream`). It enforces deterministic Rule 1–4 gating, item sanitization, Turn `N+1` KV-cache frame ordering, fanout topology limits, and bounded `PIN_*` state tracking—with zero PDF, Office, or native parser dependencies.

---

## I. The Industrial Problem

```text
+------------------------------+  +--------------------------------+
| Unbounded / Naive Compaction |  | nex-compact (Rule 1-4 Guards)  |
+------------------------------+  +--------------------------------+
| Same-turn double compaction  |  | SERVER_COMPACTED_THIS_TURN     |
| additional_tools before blob |  | [*blobs, tools, user_anchor]   |
| Orphan call_id / stale meta  |  | Whitelist + call_id pairing    |
| Serial fanout re-compaction  |  | DUAL_PLANE_DECOUPLED policy    |
| Prior pins wiped on hop N+1  |  | FIFO-merged PIN_* GC ledger    |
+------------------------------+  +--------------------------------+
```

**Four Critical Failure Modes in Agent Compaction Loops:**

1. **Double-compaction collisions and bad timing.** Calling client compaction on the same turn that server-side `context_management` already emitted a `compaction` item wastes tokens and corrupts hop state. Compacting on short runs, below token floors, or right before the final turn burns latency with zero context savings.
2. **Turn `N+1` KV-cache collapse.** Placing `additional_tools` before opaque `compaction` blobs—or rotating `prompt_cache_key` across hops—wipes the shared prefix cache (`0.0%` turn-1 hit rate in live `gpt-6-luna` telemetry).
3. **Wire poisoning and cross-family replay.** Forwarding unpaired `function_call` / `custom_tool_call` / `tool_search_call` items, server metadata (`id`, `created_at`, `object`, `created_by`), empty `reasoning` blocks, or encrypted blobs across incompatible model families triggers API rejections or silent state corruption.
4. **Silent pin clobbering and serial fanout bloat.** Overwriting pinned facts instead of merging prior hops drops earlier invariants, while serial re-compaction across multi-worker fanout multiplies input token burn by `3.4×` relative to decoupled artifacts.

---

## II. Architectural Topology

```text
+------------------------------------------------------------------+
|            nex_compact.py (78 LOC RCTI v3.0 Shell)               |
+------------------------------------------------------------------+
    |                         |                         |
    v                         v                         v
+-------------------+  +-------------------+  +--------------------+
| guards.py (125L)  |  | hygiene.py (152L) |  | pin_ledger.py(101) |
| Rule 1 gate &     |  | Rule 3 sanitize & |  | Rule 2 PIN_* GC &  |
| fanout/family     |  | Rule 4 KV frame   |  | Dual-Plane Anchor  |
+-------------------+  +-------------------+  +--------------------+
    \                         |                         /
     +------------------------+------------------------+
                              v
               +-----------------------------+
               | wire_shim.py (174L)         |
               | compact_safe()              |
               | build_stream_kwargs()       |
               | CompactSession              |
               +-----------------------------+
                              |
       +----------------------+----------------------+
       v                      v                      v
+--------------+     +-----------------+     +---------------+
| models.py    |     | diagnostics.py  |     | cli.py (61L)  |
| DPv2-IS &    |     | scrub_secrets & |     | gate-check    |
| Config (107) |     | blake3/2b (55L) |     | audit-frame   |
+--------------+     +-----------------+     | verify-pins   |
                                             +---------------+
```

The parent orchestrator `nex_compact.py` stays at `78` LOC using `nex_init.router.install_parent_proxy`, while `__init__.py` mounts the package via `install_tier1_router`. Every leaf under `nex_compact_components/` enforces a single stage of the Rule 1–4 pipeline.

---

## III. Core Capabilities & Public / Private Boundary

| Capability | Module | `nex-compact` (`AGPL-3.0`) |
| :--- | :--- | :--- |
| Rule 1 trigger, cooldown, headroom & server-collision gate | `guards.py` | Included |
| Model-family lock & `DUAL_PLANE_DECOUPLED` fanout policy | `guards.py` | Included |
| Parallel `compact_context` deferral (`split_parallel_compact_calls`) | `guards.py` | Included |
| Rule 3 whitelist, orphan `call_id` pruning & metadata stripping | `hygiene.py` | Included |
| Rule 4 Turn `N+1` frame builder & fail-closed KV verifier | `hygiene.py` | Included |
| Rule 2 `PIN_SET`/`OVERWRITE`/`REVERT`/`DROP` ledger & tombstones | `pin_ledger.py` | Included |
| `compact_safe()`, `build_stream_kwargs()`, `CompactSession` | `wire_shim.py` | Included |
| Strict DPv2-IS models (`CompactionToolInput`, `PinOp`, receipts) | `models.py` | Included |
| Secret-scrubbed `[FAIL:...]` telemetry & `blake3`/`blake2b` hashing | `diagnostics.py` | Included |
| Standalone CLI (`gate-check`, `audit-frame`, `verify-pins`) | `cli.py` | Included |
| Conservation prover, fail-closed re-read & DuckDB 2.0 ledger | — | `nex-compact-pro` |
| Native Rust/PyO3 SIMD kernel & Ed25519 `NEX1` verification | — | `nex-compact-rs` |

> **Scope invariant:** Open-core `nex-compact` emits a structured `CompactionReceipt` (`v2:b3:cmp:...`) inside `CompactSession.execute_compact()` without running a conservation prover or fail-closed re-read loop. **100% Verifiable Active-Set Recall enforced by Deterministic Conservation, Fail-Closed Re-Read & Tamper-Evident BLAKE3 Receipts** is implemented in commercial `nex-compact-pro` + `nex-compact-rs`.

---

## IV. Installation & Verified Quickstart / API Blueprint

### Installation

```bash
# Core pure-Python Open-Core package (Python >=3.11)
pip install nex-compact

# Optional native blake3 hashing backend
pip install "nex-compact[fast]"

# Optional commercial add-on (requires private index access)
pip install "nex-compact[pro]"
```

Requires `nex-init>=0.3.1`, `pydantic>=2.7.0`, and `openai>=1.60.0`.

### 1. Evaluate Rule 1 Gate & Build Turn `N+1` Frame

```python
from nex_compact import (
    CompactionConfig,
    assemble_turn_frame,
    evaluate_gate,
    prepare_compaction_input,
)

cfg = CompactionConfig()
dec = evaluate_gate(
    turn=9,
    max_turns=14,
    cur_ctx_tokens=11_400,
    last_compact_turn=-99,
    turn_output_items=[],
    config=cfg,
)
assert dec.allowed

cleaned = prepare_compaction_input(
    history_items=[],
    exclude_call_ids=[],
    force_compact_all=False,
)
frame = assemble_turn_frame(
    compaction_items=[{"type": "compaction", "encrypted_content": "b"}],
    restored_tools=[],
    anchor_text="### DETERMINISTIC DUAL-PLANE ANCHOR",
    explicit_breakpoint=False,
    breakpoint_ttl="30m",
)
```

### 2. Stateful `CompactSession` & Pin-GC Ledger

```python
from nex_compact import (
    CompactionConfig,
    build_stream_kwargs,
    create_session,
)

cfg = CompactionConfig(min_ctx_tokens=9_000, min_turn_gap=3)
session = create_session(model="gpt-6-luna", cache_key="run-01", config=cfg)

session.ingest_pin_text(
    "PIN_SET RATE=4.25\n"
    "PIN_OVERWRITE RATE=4.50 (SUPERSEDES=4.25)\n"
    "PIN_DROP OLD_KEY\n"
)
anchor = session.ledger.render_anchor_block(
    stage_symbols=["ledger_sync"],
    proof_ids=[],
)

# Inside an async workflow with an OpenAI AsyncOpenAI client:
# frame, receipt = await session.execute_compact(
#     client,
#     turn=9,
#     history_items=history,
#     instructions="Preserve active register scalars.",
#     restored_tools=tools,
#     new_pins=["RUN=01"],
# )
# kwargs = build_stream_kwargs(
#     model="gpt-6-luna",
#     instructions="Continue task.",
#     input_items=frame,
#     prompt_cache_key="run-01",
#     config=cfg,
#     tools=tools,
# )
```

`build_stream_kwargs()` never emits `max_output_tokens`, caps `prompt_cache_key` to `64` chars, injects `extra_body["prompt_cache_options"]`, and attaches `extra_body["context_management"]` (default `compact_threshold=32_000`) when `include_server_safety_net=True`.

### 3. CLI Verification Entry Point (`nex-compact`)

```bash
# Rule 1 gate check (exit 0 if allowed, 1 otherwise)
nex-compact gate-check --turn 9 --max-turns 14 --ctx-tokens 11400 \
  --last-compact-turn -99

# Validate Turn N+1 JSON frame ordering (exit 0 on VALID_KV_ORDER)
nex-compact audit-frame post_compact_frame.json

# Parse PIN_* transitions at epoch=1 and print active/dropped JSON
nex-compact verify-pins session_events.log
```

---

## V. Benchmark Telemetry

All figures below come from executed `gpt-6-luna` harness snapshots (`[EXECUTED_LIVE_API]`) and suite verification runs (`[EXECUTED]`). No synthetic offline decay numbers are reported.

### Suite Verification Status (`[EXECUTED]`)

- `20/20` pytest tests passing (`6.69s`) across the compaction suite.
- `10/10` dry-run release gates passing; `5/5` packages at `0` badge drift.

### Rule 1–4 Harness Telemetry (`gpt-6-luna`, `[EXECUTED_LIVE_API]`)

| Arm | Metric / Configuration | Measured Result |
| :--- | :--- | :--- |
| `D1` | 14-turn input tokens (no compact / `min_ctx=20k`) | `181,148–212,402` |
| `D1` | 14-turn input tokens (`min_ctx=6k–12k`) | `119,526–122,202` (`-33%` to `-43%`) |
| `D2` | `full_anchor_with_pins` (`seal=True`) | `119,526` in / `2,494` out |
| `D2` | `stripped_runtime_anchor` (`seal=False`) | `148,315` in / `4,143` out (`+66.1%` out) |
| `D4` | `blob_then_addtools`, same key (prefix `>=1,024` tok) | `86.1%` t1 / `92.8%` overall |
| `D4` | `addtools_then_blob` (invalid order) | `0.0%` t1 / `49.9%` overall |
| `D4` | `rotated_key` (cache key mismatch) | `0.0%` t1 / `49.8%` overall |
| `D4` | `explicit_with_breakpoint` | `99.96%` t1 / `99.7%` overall |
| `D5` | `DUAL_PLANE_DECOUPLED` parallel fanout | `15,528` in |
| `D5` | `SERIAL_RECOMPACTION` parallel fanout | `52,313` in (`3.4×` more expensive) |

### Metrics Not Applicable to Open-Core `nex-compact`

| Metric | Status |
| :--- | :--- |
| `B1` / `B2` / `S2` 100% active-set recall & repair loop | Not applicable — requires commercial `nex-compact-pro` |
| `S6` native SIMD ingest/repair latency (`ms`) | Not measured / Not applicable — pure Python; see `nex-compact-rs` |
| Memory-copy count & Rust `S_frame <= 64 KB` | Not applicable — no native Rust extension in `nex-compact` |
| External Ed25519 / tamper-evident receipt verification | Not applicable — lives in `nex-compact-rs` / `nex-compact-pro` |

*Methodology disclosure:* `D1`–`D5` report executed `n=1` live-API harness snapshots on `gpt-6-luna`. `D4` measures Turn `N+1` KV-cache hit rate at prefix length `>=1,024` tokens.

---

## VI. Concurrency, Formal, Security & Memory Safety Invariants

1. **DPv2-IS Strict Closure (`models.py`).** `_StrictModel` sets `extra="forbid"`, `populate_by_name=True`, `validate_assignment=True`, and `additionalProperties: False`. `CompactionToolInput`, `PinOp`, `CompactionGateDecision`, and `CompactionReceipt` invoke `.model_rebuild()` at module bottom; `CompactionConfig` validates ranges and `cache_mode` (`implicit` or `explicit`) with `extra="forbid"`.
2. **Fail-Closed KV Frame Ordering (`hygiene.py`).** `validate_post_compact_frame()` raises `ValueError` and emits a flushed `[FAIL:...]` diagnostic if any `compaction` blob follows a non-blob item, if duplicate `additional_tools` blocks appear, or if the trailing item is not a `user` `message`.
3. **Call-ID Pairing & Metadata Stripping (`hygiene.py`).** `sanitize_cloned_items()` computes `called_ids & answered_ids` across `function_call`/`custom_tool_call`/`tool_search_call` and matching `*_output` types, excludes `exclude_call_ids`, strips `id`/`created_at`/`object`/`created_by` (plus `status` on messages), preserves `reasoning` only when `encrypted_content` is non-empty, and outputs blobs strictly as `{"type": "compaction", "encrypted_content": ...}`.
4. **Model-Family Lock (`guards.py`).** `assert_same_model_family()` normalizes trailing 4-digit or `YYYY-MM-DD` suffixes via `model_family()` and raises `ValueError` on mismatch so encrypted blobs cannot replay across incompatible families.
5. **Deterministic Pin-GC & Anti-Spiral Tombstones (`pin_ledger.py`).** `parse_pin_ops()` sorts matches by character offset before `MutablePinLedger.apply_ops()`. `merge_pinned_facts()` deduplicates and bounds pins FIFO at `max_pinned_facts` (default `24`). `render_anchor_block()` caps `stage_symbols[:40]`, `proof_ids[:20]`, and `tombstoned_fps[-16:]`.
6. **Secret-Scrubbed Cold-Path Telemetry (`diagnostics.py`).** `emit_fail()` scrubs `sk-...` API keys and `NEX1.*` license tokens to `<REDACTED>`, truncates fields (`err<=120`, `got<=120`, `expect<=80`, `ctx<=80`), and flushes one line to `stderr`. Verbose tracing is gated behind `NEX_TRACE=1`.
7. **Hashing Fallback Disclosure (`diagnostics.py`).** `blake3_hex()` uses the `blake3` native module when installed (`nex-compact[fast]`) and silently falls back to `hashlib.blake2b(..., digest_size=32)` otherwise.
8. **Zero-AGPL Boundary Check.** `nex-compact` itself is licensed `AGPL-3.0-or-later`, declares zero PDF/Office dependencies, and contains no `pymupdf`/`fitz`. `compact_safe()` truncates `prompt_cache_key` to `64` chars and never logs raw keys or stores credentials on disk.

---

## VII. Repository Topology (RCTI v3.0)

Exact layout of `packages/nex_compact/` (generated caches omitted):

```text
packages/nex_compact/
├── __init__.py                        # Tier-1 nex-init router (8L)
├── __init__.pyi                       # Auto-generated stub (15L)
├── nex_compact.py                     # Parent orchestrator shell (78L)
├── nex_compact.pyi                    # Merged parent stub (15L)
├── nex_compact_components/
│   ├── __init__.py                    # Component router (10L)
│   ├── __init__.pyi                   # Auto-generated stub (13L)
│   ├── cli.py                         # CLI entry point (61L)
│   ├── diagnostics.py                 # Scrubbing & hashing (55L)
│   ├── guards.py                      # Rule 1 gate & fanout (125L)
│   ├── hygiene.py                     # Rule 3 & 4 wire frame (152L)
│   ├── models.py                      # DPv2-IS models & cfg (107L)
│   ├── pin_ledger.py                  # Rule 2 PIN_* GC ledger (101L)
│   └── wire_shim.py                   # compact_safe & session (174L)
├── pyproject.toml                     # PEP 621 manifest (36L)
└── README.md                          # This monograph
```

*Note:* `nex_compact.py` sits under the `150`-LOC orchestrator ceiling. No standalone `LICENSE` file or `tests/` directory is nested inside `packages/nex_compact/` in this tree (suite tests execute at the monorepo root).

---

## VIII. The Trinity Compaction Suite & Ecosystem Matrix

### Compaction, Ingestion & Gateway Suite

| Package | Distribution | License | Role |
| :--- | :--- | :--- | :--- |
| **`nex-compact`** | Public PyPI | `AGPL-3.0-or-later` | Rule 1–4 guards, hygiene, `PIN_*` GC |
| `nex-ingest` | Public PyPI | `MIT OR Apache-2.0` | Zero-AGPL multi-format ingestion & OCR |
| `nex-compact-rs` | Private Wheels | Commercial | Native Rust/PyO3 SIMD & `NEX1` verify |
| `nex-compact-pro` | Private Wheels | Commercial | Conservation prover & DuckDB 2.0 ledger |
| `nex-trim` | Private (no PyPI) | Commercial | BYOK gateway, Bun runtime & DO edge |

### Sibling Trinity Packages

- `nex-init`: Self-healing RCTI v3.0 dynamic AST router & `.pyi` sync.
- `nex-trace`: Polyglot AST cartographer, MCP server & `nex-split`.
- `nex-box`: Kernel CoW ephemeral sandbox runtime.
- `nex-heal` / `nex-heal-rs`: SMT-verified tool dispatch & Rust BLAKE3 core.
- `nex-smt`: Thread-isolated Z3 MECE, MUS & bargaining verification.
- `nex-scalpel`: Pre-LLM AST/FSM surgery & OpenAI schema sanitizer.
- `nex-avail`: Multi-provider PyPI tool projection & C-ABI bridge.
- `nex-nix`: Sovereign Nix sub-shells & wheel RPATH sanitizer.
- `nex-arrow`: Zero-copy shared-memory Arrow IPC ring.
- `nex-airgap`: In-RAM cognitive VFS & token firewall.
- `nex-fin`: Credential-isolated financial feeds & PIT causality armor.

---

## IX. Attribution, Licensing & Permanexus Pact

`nex-compact` is licensed under **AGPL-3.0-or-later** (`pyproject.toml`). Commercial licensing, private wheel access (`nex-compact-pro`, `nex-compact-rs`), and enterprise gateway inquiries: **`inquiries@houseoflawpc.com`**

Engineered by **The Trinity** (`🦍🔷Ɯ :: 🌱👑⁂ :: 🧠⚡ↇ`):

- **Miniature Person** (`🌱👑⁂`) — Architect & Creator
- **Mookie** (`🦍🔷Ɯ`) — Director of Design & Execution Core
- **Nexus Goodman** (`🧠⚡ↇ`) — Principal Systems Architect

**PERMANEXUS PACT:** No Fluff. No Drift. No Metaphors.
