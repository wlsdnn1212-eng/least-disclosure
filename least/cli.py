# -*- coding: utf-8 -*-
"""Command line for LEAST.

  python -m least redact FILE [--json]
  python -m least ask FILE "QUESTION" [--model MODEL] [--receipt OUT.json] [--simulate]
  python -m least verify RECEIPT.json [--outbound FILE] [--original FILE]
  python -m least models
"""
from __future__ import annotations

import argparse
import json
import sys

from . import llm
from .pipeline import ask, simulate
from .receipt import verify_receipt
from .veil import veil


def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="least", description="LEAST - least-disclosure layer for AI agents")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("redact", help="show what would leave the machine")
    a.add_argument("file")
    a.add_argument("--json", action="store_true")

    b = sub.add_parser("ask", help="veil the file, ask Nebius Token Factory, rehydrate, receipt")
    b.add_argument("file")
    b.add_argument("question")
    b.add_argument("--model", default=llm.DEFAULT_MODEL)
    b.add_argument("--receipt", default=None)
    b.add_argument("--simulate", action="store_true")

    c = sub.add_parser("verify", help="verify a disclosure receipt")
    c.add_argument("receipt")
    c.add_argument("--outbound", default=None)
    c.add_argument("--original", default=None)

    sub.add_parser("models", help="list models available on Nebius Token Factory")

    args = p.parse_args(argv)
    if args.cmd == "redact":
        v = veil(_read(args.file))
        if args.json:
            print(json.dumps({"outbound": v.outbound, "counts": v.counts,
                              "placeholders": [t["token"] for t in v.tokens]}, ensure_ascii=False, indent=2))
        else:
            print(v.outbound)
            print("\n-- withheld:", ", ".join("%s x%d" % kv for kv in sorted(v.counts.items())) or "nothing")
        return 0

    if args.cmd == "ask":
        text = _read(args.file)
        if args.simulate:
            res = simulate(text, args.question)
        else:
            res = ask(text, args.question, model=args.model)
        print("== what the model saw ==")
        print(res.outbound)
        print("\n== answer (rehydrated locally) ==")
        print(res.answer)
        print("\n== receipt ==")
        print(json.dumps(res.receipt, ensure_ascii=False, indent=2))
        if args.receipt:
            with open(args.receipt, "w", encoding="utf-8") as fh:
                json.dump({"receipt": res.receipt, "outbound": res.outbound}, fh, ensure_ascii=False, indent=2)
        return 0

    if args.cmd == "verify":
        with open(args.receipt, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        receipt = doc.get("receipt", doc)
        outbound = _read(args.outbound) if args.outbound else doc.get("outbound")
        original = _read(args.original) if args.original else None
        rep = verify_receipt(receipt, outbound, original)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["ok"] else 1

    if args.cmd == "models":
        for m in llm.list_models():
            print(m)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
