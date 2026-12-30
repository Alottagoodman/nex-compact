"""Rule 4 SDK wire shim (prompt_cache_key + implicit/explicit mode) and CompactSession orchestrator."""
from __future__ import annotations
import inspect
from typing import Any, Dict, List, Optional, Sequence
from .diagnostics import blake3_hex, emit_fail, get_field, receipt_hash_prefix, sha256_hex
from .guards import assert_same_model_family, check_compact_gate
from .hygiene import build_post_compact_frame, extract_compaction_blobs, sanitize_cloned_items, validate_post_compact_frame
from .models import CompactionConfig, CompactionGateDecision, CompactionReceipt
from .pin_ledger import MutablePinLedger, parse_pin_ops

async def compact_safe(client: Any, *, prompt_cache_key: Optional[str] = None, cache_mode: str = "implicit", **kwargs: Any) -> Any:
    """Invoke client.responses.compact() forwarding prompt_cache_key & cache_mode via extra_body fallback."""
    fn = client.responses.compact
    pck = prompt_cache_key[:64] if prompt_cache_key else None
    try:
        sig = inspect.signature(fn)
        has_pck = "prompt_cache_key" in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
    except (TypeError, ValueError):
        has_pck = False
    call_base = dict(kwargs)
    if has_pck and pck:
        call_base["prompt_cache_key"] = pck
    drop_eb_pck = False
    drop_eb_pco = False
    for _ in range(3):
        eb = dict(call_base.get("extra_body") or {})
        if pck and not has_pck and not drop_eb_pck:
            eb["prompt_cache_key"] = pck
        else:
            eb.pop("prompt_cache_key", None)
        if not drop_eb_pco:
            eb.setdefault("prompt_cache_options", {"mode": cache_mode})
        else:
            eb.pop("prompt_cache_options", None)
        req = {k: v for k, v in call_base.items() if k != "extra_body"}
        if eb:
            req["extra_body"] = eb
        try:
            return await fn(**req)
        except TypeError as exc:
            if pck and has_pck and "prompt_cache_key" in str(exc):
                has_pck = False
                call_base.pop("prompt_cache_key", None)
                continue
            raise
        except Exception as exc:
            msg = str(exc)
            if "prompt_cache_key" in msg and not drop_eb_pck:
                drop_eb_pck = True
                continue
            if "prompt_cache_options" in msg and not drop_eb_pco:
                drop_eb_pco = True
                continue
            emit_fail("nex_compact.wire_shim", "compact_safe", exc, "200_OK", msg[:120], f"pck={pck}")
            raise
    return await fn(**call_base)

def build_stream_kwargs(
    *,
    model: str,
    instructions: str,
    input_items: Sequence[Dict[str, Any]],
    prompt_cache_key: str,
    config: CompactionConfig,
    tools: Optional[Sequence[Dict[str, Any]]] = None,
    conversation_id: Optional[str] = None,
    include_server_safety_net: bool = True,
) -> Dict[str, Any]:
    """Assemble Rule 1+4 compliant kwargs for client.responses.stream() (never emits max_output_tokens)."""
    kw: Dict[str, Any] = {
        "model": model,
        "instructions": instructions,
        "input": list(input_items),
        "tools": list(tools or []),
        "prompt_cache_key": prompt_cache_key[:64],
        "extra_body": {"prompt_cache_options": {"mode": config.cache_mode}},
    }
    if conversation_id:
        kw["conversation"] = conversation_id
    if include_server_safety_net:
        kw["extra_body"]["context_management"] = [{"type": "compaction", "compact_threshold": int(config.server_compact_threshold)}]
    return kw

class CompactSession:

    def __init__(self, *, model: str, cache_key: str, config: Optional[CompactionConfig] = None) -> None:
        self.model = model
        self.cache_key = cache_key[:64]
        self.config = config if config is not None else CompactionConfig()
        self.ledger = MutablePinLedger(max_pinned_facts=self.config.max_pinned_facts)
        self.epoch = 0
        self.last_compact_turn = -99
        self.last_ctx_tokens = 0
        self.receipts: List[CompactionReceipt] = []

    def check_gate(self, *, turn: int, max_turns: int, cur_ctx_tokens: int, turn_output_items: Sequence[Any]) -> CompactionGateDecision:
        self.last_ctx_tokens = cur_ctx_tokens
        decision = check_compact_gate(
            turn=turn,
            max_turns=max_turns,
            cur_ctx_tokens=cur_ctx_tokens,
            last_compact_turn=self.last_compact_turn,
            turn_output_items=turn_output_items,
            config=self.config,
            compactions_done=self.epoch,
        )
        if decision.status.value == "SERVER_COMPACTED_THIS_TURN":
            self.last_compact_turn = turn
            self.last_ctx_tokens = 0
            self.epoch += 1
        return decision

    def ingest_pin_text(self, text: str) -> None:
        self.ledger.apply_ops(parse_pin_ops(text, epoch=self.epoch + 1))

    async def execute_compact(
        self,
        client: Any,
        *,
        turn: int,
        history_items: Sequence[Any],
        instructions: str,
        restored_tools: Sequence[Dict[str, Any]],
        new_pins: Sequence[str] = (),
        exclude_call_ids: Sequence[str] = (),
        force_compact_all: bool = False,
        stage_symbols: Optional[List[str]] = None,
        proof_ids: Optional[List[str]] = None,
        target_model: Optional[str] = None,
    ) -> tuple[List[Dict[str, Any]], CompactionReceipt]:
        fam = assert_same_model_family(self.model, target_model or self.model)
        self.ledger.merge_pinned_facts(new_pins)
        c_in = sanitize_cloned_items(
            history_items,
            exclude_call_ids=set(exclude_call_ids),
            flip_user_to_assistant=force_compact_all,
        )
        c_resp = await compact_safe(
            client,
            model=self.model,
            input=c_in,
            instructions=instructions,
            prompt_cache_key=self.cache_key,
            cache_mode=self.config.cache_mode,
        )
        blobs = extract_compaction_blobs(c_resp)
        anchor = self.ledger.render_anchor_block(stage_symbols=stage_symbols, proof_ids=proof_ids)
        frame = build_post_compact_frame(
            compaction_items=blobs,
            restored_tools=restored_tools,
            anchor_text=anchor,
            explicit_breakpoint=(self.config.cache_mode == "explicit"),
        )
        validate_post_compact_frame(frame)
        self.epoch += 1
        self.last_compact_turn = turn
        self.last_ctx_tokens = 0
        blob_concat = "".join(b["encrypted_content"] for b in blobs)
        blob_sha = sha256_hex(blob_concat, 64)
        anchor_check = "\n".join(
            ln for ln in anchor.splitlines() if not ln.startswith("GC_DROPPED_KEYS:")
        )
        active_ok = all(str(v) in anchor_check for v in self.ledger.active.values())
        rid = f"{receipt_hash_prefix('cmp')}{blake3_hex(f'{fam}|{self.epoch}|{blob_sha}|{len(self.ledger.active)}|{active_ok}', 32)}"
        receipt = CompactionReceipt(
            receipt_id=rid,
            model_family=fam,
            epoch=self.epoch,
            blob_sha256=blob_sha,
            blob_chars=len(blob_concat),
            active_pin_count=len(self.ledger.active),
            dropped_pin_count=len(self.ledger.dropped),
            conserved=active_ok,
        )
        self.receipts.append(receipt)
        return frame, receipt
