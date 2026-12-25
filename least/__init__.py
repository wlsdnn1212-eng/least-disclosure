# -*- coding: utf-8 -*-
"""LEAST - the least-disclosure layer for AI agents.

Ask anything. Send the least.
"""
from .detectors import Span, detect_all, luhn_valid, _rrn_check  # noqa: F401
from .veil import PLACEHOLDER_RE, Policy, VeilResult, rehydrate, veil  # noqa: F401
from .receipt import make_receipt, verify_receipt, chain, outbound_hash  # noqa: F401
from .pipeline import AskResult, ask, simulate  # noqa: F401

__all__ = [
    "Span", "detect_all", "luhn_valid", "Policy", "VeilResult", "veil", "rehydrate",
    "PLACEHOLDER_RE", "make_receipt", "verify_receipt", "chain", "outbound_hash",
    "AskResult", "ask", "simulate",
]
__version__ = "1.0.0"
