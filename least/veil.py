# -*- coding: utf-8 -*-
"""The veil: replace detected spans with typed, reversible placeholders.

Placeholders are plain ASCII tokens of the form ``[KIND_n]``.  They are stable
within a session (the same value always maps to the same token, so a model can
compare, sort or aggregate mentions), typed (so the model knows what sort of
thing it is reasoning about) and reversible only on this machine.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .detectors import Span, detect_all

PLACEHOLDER_RE = re.compile(r"\[([A-Z][A-Z0-9_]{0,23})_(\d{1,4})\]")


@dataclass(frozen=True)
class Policy:
    """A disclosure policy: which kinds, if any, are allowed to leave unmasked."""

    policy_id: str = "minimal-v1"
    allow: frozenset = frozenset()
    lexicon: Tuple[Tuple[str, str], ...] = ()

    def with_lexicon(self, lexicon: Sequence[Tuple[str, str]]) -> "Policy":
        return Policy(self.policy_id, self.allow, tuple(lexicon))


@dataclass
class VeilResult:
    original: str
    outbound: str
    spans: List[Span] = field(default_factory=list)       # masked spans (original offsets)
    allowed: List[Span] = field(default_factory=list)     # detected but allowed through
    tokens: List[dict] = field(default_factory=list)      # {token, kind, ordinal, start, end}
    value_to_token: Dict[str, str] = field(default_factory=dict)
    token_to_value: Dict[str, str] = field(default_factory=dict)
    counts: Dict[str, int] = field(default_factory=dict)

    def masked_chars(self) -> int:
        return sum(sp.end - sp.start for sp in self.spans)


def veil(text: str, policy: Optional[Policy] = None, lexicon: Optional[Sequence[Tuple[str, str]]] = None) -> VeilResult:
    """Mask every detected sensitive span in ``text`` under ``policy``.

    ``lexicon`` overrides (or adds to) ``policy.lexicon``.
    """
    policy = policy or Policy()
    lex = tuple(lexicon) if lexicon is not None else policy.lexicon

    spans = detect_all(text, lex)
    keep: List[Span] = []
    allowed: List[Span] = []
    for sp in spans:
        if sp.kind in policy.allow:
            allowed.append(sp)
        else:
            keep.append(sp)

    # Deterministic per-value token assignment: same value -> same token.
    counters: Dict[str, int] = {}
    value_to_token: Dict[str, str] = {}
    token_to_value: Dict[str, str] = {}
    tokens: List[dict] = []

    out_parts: List[str] = []
    cursor = 0
    for sp in keep:
        out_parts.append(text[cursor:sp.start])
        tok = value_to_token.get(sp.value)
        if tok is None:
            counters[sp.kind] = counters.get(sp.kind, 0) + 1
            tok = "[%s_%d]" % (sp.kind, counters[sp.kind])
            value_to_token[sp.value] = tok
            token_to_value[tok] = sp.value
            tokens.append({"token": tok, "kind": sp.kind, "ordinal": counters[sp.kind],
                           "start": sp.start, "end": sp.end})
        out_parts.append(tok)
        cursor = sp.end
    out_parts.append(text[cursor:])

    return VeilResult(
        original=text,
        outbound="".join(out_parts),
        spans=keep,
        allowed=allowed,
        tokens=tokens,
        value_to_token=value_to_token,
        token_to_value=token_to_value,
        counts=dict(counters),
    )


def rehydrate(text: str, token_to_value: Dict[str, str]) -> Tuple[str, dict]:
    """Put the originals back into a model answer and report what happened.

    The report flags:
      * ``unknown``  - placeholders the model invented (not in our map),
      * ``unused``   - placeholders we sent that the answer never referenced,
      * ``restored`` - how many placeholders were resolved.
    """
    restored = 0
    unknown: List[str] = []
    used = set()

    def sub(m: "re.Match[str]") -> str:
        nonlocal restored
        tok = m.group(0)
        if tok in token_to_value:
            restored += 1
            used.add(tok)
            return token_to_value[tok]
        unknown.append(tok)
        return tok

    out = PLACEHOLDER_RE.sub(sub, text)
    report = {
        "restored": restored,
        "unknown": sorted(set(unknown)),
        "unused": sorted(set(token_to_value) - used),
        "complete": not unknown,
    }
    return out, report
