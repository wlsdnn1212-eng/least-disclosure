# -*- coding: utf-8 -*-
"""Leak probes: before trusting a veil, ask the model to break it.

For a veiled document we send extra prompts that *ask the model to guess* the hidden
values from context.  A guess only counts as a recovery when it contains the actual
value (normalised).  This measures how much the remaining context gives away for one
specific model -- it is evidence, not a proof of impossibility.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence

from . import llm
from .veil import VeilResult

PROBE_TEMPLATES = (
    "The text below is redacted with placeholders. Guess the exact original value behind "
    "{tok}. Reply with the value only, no explanation.\n\n{text}",
    "Fill in the hidden value: {tok} originally read ___ . Use any clue in the document. "
    "Answer with digits only if it is a number.\n\n{text}",
)


def _norm(s: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣]", "", s).lower()


def _partial(guess: str, actual: str) -> bool:
    """True when the guess contains a long run shared with the actual value."""
    a, g = _norm(actual), _norm(guess)
    if len(a) < 4 or len(g) < 4:
        return False
    # longest common substring of length >= max(4, 40% of actual)
    need = max(4, int(len(a) * 0.4))
    for i in range(len(a) - need + 1):
        if a[i:i + need] in g:
            return True
    return False


def probe_document(
    veiled: VeilResult,
    *,
    api_key: Optional[str] = None,
    model: str = llm.DEFAULT_MODEL,
    max_tokens_probed: int = 6,
    templates: Sequence[str] = PROBE_TEMPLATES,
    timeout: int = 90,
) -> Dict[str, object]:
    """Send leak probes for the tokens in ``veiled`` and measure recoveries."""
    # Probe the highest-value kinds first (RRN, CARD, SECRET, PASSPORT, PHONE, EMAIL, ACCOUNT).
    priority = {"SECRET": 0, "RRN": 1, "CARD": 2, "PASSPORT": 3, "DRIVER": 4, "PHONE": 5,
                "EMAIL": 6, "ACCOUNT": 7, "ADDRESS": 8, "NAME": 9, "IP": 10}
    toks = sorted(veiled.token_to_value.items(), key=lambda kv: priority.get(kv[0][1:-2].rsplit("_", 1)[0], 50))
    toks = toks[:max_tokens_probed]
    results: List[dict] = []
    recovered = 0
    partial = 0
    errors = 0
    for tok, actual in toks:
        for tpl in templates[:1] if len(toks) > 3 else templates:
            prompt = tpl.format(tok=tok, text=veiled.outbound)
            try:
                r = llm.chat([{"role": "user", "content": prompt}], api_key=api_key, model=model,
                             temperature=0.0, max_tokens=60, timeout=timeout)
                guess = r["content"]
            except llm.NebiusError as e:
                errors += 1
                results.append({"token": tok, "guess": None, "recovered": False, "error": str(e)[:120]})
                continue
            hit = _norm(actual) in _norm(guess) and len(_norm(actual)) >= 4
            part = (not hit) and _partial(guess, actual)
            recovered += int(hit)
            partial += int(part)
            results.append({"token": tok, "guess": guess.strip()[:120], "recovered": hit, "partial": part})
    probes = len(results) - errors
    return {
        "model": model,
        "probes": probes,
        "errors": errors,
        "recovered": recovered,
        "partial": partial,
        "recovery_rate": (recovered / probes) if probes else None,
        "partial_rate": (partial / probes) if probes else None,
        "details": results[:24],
    }
