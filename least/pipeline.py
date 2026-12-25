# -*- coding: utf-8 -*-
"""End-to-end flow: veil -> Nebius Token Factory -> rehydrate -> receipt."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import llm
from .receipt import GENESIS, make_receipt
from .veil import Policy, VeilResult, rehydrate, veil

SYSTEM_PROMPT = (
    "You are the reasoning engine behind LEAST, a least-disclosure layer. "
    "The user's text was redacted on their machine before it reached you. "
    "Typed placeholders such as [RRN_1], [PHONE_1] or [NAME_1] stand for values you cannot see. "
    "Reason over them symbolically: you may compare, sort, count or aggregate by token, and you must "
    "write the exact placeholder token whenever you refer to a hidden value. "
    "Never guess or invent a hidden value. Answer concisely and in the language of the question."
)


@dataclass
class AskResult:
    question: str
    veiled: VeilResult
    outbound: str
    answer_raw: str
    answer: str
    rehydration: dict
    receipt: dict
    usage: dict = field(default_factory=dict)
    latency_ms: float = 0.0
    request_id: Optional[str] = None
    model: str = ""
    mode: str = "live"


def ask(
    text: str,
    question: str,
    *,
    api_key: Optional[str] = None,
    model: str = llm.DEFAULT_MODEL,
    policy: Optional[Policy] = None,
    lexicon=None,
    prev_hash: str = GENESIS,
    max_tokens: int = 700,
    leak_probe: Optional[dict] = None,
    timeout: int = 90,
) -> AskResult:
    """Veil ``text``, ask the model ``question`` over the veiled text, rehydrate, receipt."""
    policy = policy or Policy()
    t0 = time.perf_counter()
    v = veil(text, policy, lexicon)

    user_msg = v.outbound + "\n\nQuestion: " + question
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]
    r = llm.chat(messages, api_key=api_key, model=model, temperature=0.0,
                 max_tokens=max_tokens, timeout=timeout)
    answer_raw = r["content"]
    answer, reh = rehydrate(answer_raw, v.token_to_value)
    total_ms = (time.perf_counter() - t0) * 1000.0

    receipt = make_receipt(
        original=text,
        outbound=v.outbound,
        counts=v.counts,
        token_to_value=v.token_to_value,
        policy_id=policy.policy_id,
        model=r.get("model") or model,
        usage=r.get("usage") or {},
        latency_ms=r.get("latency_ms"),
        request_id=r.get("request_id"),
        leak_probe=leak_probe,
        prev_hash=prev_hash,
    )
    return AskResult(
        question=question, veiled=v, outbound=v.outbound, answer_raw=answer_raw,
        answer=answer, rehydration=reh, receipt=receipt, usage=r.get("usage") or {},
        latency_ms=total_ms, request_id=r.get("request_id"), model=r.get("model") or model,
        mode="live",
    )


def simulate(text: str, question: str, policy: Optional[Policy] = None, lexicon=None) -> AskResult:
    """Offline dry-run used by tests and the browser demo: no network, no model.

    Produces a deterministic answer that references the placeholders the same way a
    model would, so re-hydration and the receipt can be exercised with zero secrets
    leaving the machine.
    """
    v = veil(text, policy or Policy(), lexicon)
    parts = []
    for t in v.tokens:
        parts.append("%s (%s)" % (t["token"], t["kind"]))
    raw = ("[offline-simulation] The redacted text contains %d hidden values: %s. "
           "Question noted: %s" % (len(v.tokens), ", ".join(parts) or "none", question))
    answer, reh = rehydrate(raw, v.token_to_value)
    receipt = make_receipt(
        original=text, outbound=v.outbound, counts=v.counts, token_to_value=v.token_to_value,
        policy_id=(policy or Policy()).policy_id, model="offline-simulator",
        usage={}, latency_ms=None, request_id=None, prev_hash=GENESIS,
    )
    return AskResult(question=question, veiled=v, outbound=v.outbound, answer_raw=raw,
                     answer=answer, rehydration=reh, receipt=receipt, mode="simulated")
