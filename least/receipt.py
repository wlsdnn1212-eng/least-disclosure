# -*- coding: utf-8 -*-
"""Disclosure receipts: a tamper-evident record of exactly what left the machine.

A receipt never contains the sensitive values.  It commits to the outbound payload
(SHA-256 over the exact bytes sent to the model), to the inbound text with a
per-receipt salt, and to the placeholder map (by digest), and it is hash-chained to
the previous receipt.  Anyone holding the outbound payload can re-compute the hash
and verify the receipt without learning a single secret.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

GENESIS = "0" * 64
RECEIPT_VERSION = "least-receipt/1"


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def outbound_hash(outbound_text: str) -> str:
    """SHA-256 over the exact UTF-8 bytes that are handed to the model client."""
    return sha256_hex(outbound_text.encode("utf-8"))


def new_salt() -> str:
    return os.urandom(16).hex()


def make_receipt(
    *,
    original: str,
    outbound: str,
    counts: Dict[str, int],
    token_to_value: Dict[str, str],
    policy_id: str,
    model: str,
    endpoint_host: str = "api.tokenfactory.nebius.com",
    usage: Optional[Dict[str, Any]] = None,
    latency_ms: Optional[float] = None,
    request_id: Optional[str] = None,
    leak_probe: Optional[Dict[str, Any]] = None,
    prev_hash: str = GENESIS,
    ts: Optional[float] = None,
) -> Dict[str, Any]:
    """Build a receipt.  ``original`` is only ever hashed (salted), never stored."""
    ts = time.time() if ts is None else ts
    salt = new_salt()
    map_digest = sha256_hex(_canon(token_to_value))
    body: Dict[str, Any] = {
        "version": RECEIPT_VERSION,
        "ts": datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds"),
        "policy_id": policy_id,
        "model": model,
        "endpoint_host": endpoint_host,
        "inbound_sha256": sha256_hex(bytes.fromhex(salt) + original.encode("utf-8")),
        "inbound_salt": salt,
        "outbound_sha256": outbound_hash(outbound),
        "outbound_bytes": len(outbound.encode("utf-8")),
        "entities": dict(sorted(counts.items())),
        "placeholders": sum(counts.values()),
        "map_sha256": map_digest,
        "usage": usage or {},
        "latency_ms": round(latency_ms, 2) if latency_ms is not None else None,
        "request_id": request_id,
        "leak_probe": leak_probe,
        "prev_hash": prev_hash,
    }
    body["hash"] = sha256_hex(_canon({k: v for k, v in body.items() if k != "hash"}))
    body["receipt_id"] = "LSR-" + body["hash"][:12]
    return body


def verify_receipt(receipt: Dict[str, Any], outbound: Optional[str] = None,
                   original: Optional[str] = None) -> Dict[str, Any]:
    """Recompute the receipt's hashes.  Returns a report; never raises on mismatch."""
    errors: List[str] = []
    body = {k: v for k, v in receipt.items() if k not in ("hash", "receipt_id")}
    recomputed = sha256_hex(_canon(body))
    if recomputed != receipt.get("hash"):
        errors.append("hash_mismatch")

    ok_outbound: Optional[bool] = None
    if outbound is not None:
        ok_outbound = outbound_hash(outbound) == receipt.get("outbound_sha256")
        if not ok_outbound:
            errors.append("outbound_hash_mismatch")

    ok_inbound: Optional[bool] = None
    if original is not None and receipt.get("inbound_salt"):
        try:
            salt = bytes.fromhex(receipt["inbound_salt"])
            ok_inbound = sha256_hex(salt + original.encode("utf-8")) == receipt.get("inbound_sha256")
            if not ok_inbound:
                errors.append("inbound_hash_mismatch")
        except ValueError:
            errors.append("inbound_salt_invalid")

    return {
        "ok": not errors,
        "hash_match": recomputed == receipt.get("hash"),
        "outbound_match": ok_outbound,
        "inbound_match": ok_inbound,
        "errors": errors,
        "receipt_id": receipt.get("receipt_id"),
    }


def chain(receipts: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Verify a list of receipts forms an unbroken hash chain."""
    prev = GENESIS
    n = 0
    for r in receipts:
        if r.get("prev_hash") != prev:
            return {"ok": False, "checked": n, "error": "prev_hash_mismatch", "at": r.get("receipt_id")}
        body = {k: v for k, v in r.items() if k not in ("hash", "receipt_id")}
        if sha256_hex(_canon(body)) != r.get("hash"):
            return {"ok": False, "checked": n, "error": "hash_mismatch", "at": r.get("receipt_id")}
        prev = r["hash"]
        n += 1
    return {"ok": True, "checked": n}
