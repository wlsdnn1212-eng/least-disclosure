#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LEAST benchmark — every number here is measured on this machine.

Offline sections (always run):
  1. detector precision / recall per kind on a synthetic bilingual corpus (seed 20261225)
  2. why validators matter: naive regex vs checksum/Luhn-validated rules
  3. non-disclosure: after veil(), 0 of the gold values survive in the outbound text
  4. rehydration round-trip
  5. veil() latency and payload sizes

Live section (runs when NEBIUS_API_KEY is set):
  6. utility: same questions, raw vs veiled, answered by a Nebius Token Factory model
  7. leak probes: the model is asked to guess hidden values from the veiled text
  8. Token Factory latency and token usage
"""
from __future__ import annotations

import json
import os
import platform
import statistics
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from bench import corpus  # noqa: E402
from least import audit, llm  # noqa: E402
from least.detectors import _CARD_RE, _RRN_RE, detect_all, luhn_valid, _rrn_check  # noqa: E402
from least.pipeline import ask  # noqa: E402
from least.receipt import verify_receipt  # noqa: E402
from least.veil import rehydrate, veil  # noqa: E402

OUT = os.path.join(HERE, "results.json")
TRANSCRIPT = os.path.join(HERE, "live_transcript.json")

LEXICON = [("CLIENT", c) for c in corpus.COMPANIES] + [("PROJECT", p) for p in corpus.PROJECTS]


def _pct(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, int(round((p / 100.0) * (len(xs) - 1)))))
    return xs[k]


# --------------------------------------------------------------------------- #
# 1 & 2. detector accuracy
# --------------------------------------------------------------------------- #
def detector_section(docs):
    stats = {}
    fp_total = fn_total = tp_total = 0
    gold_total = 0
    fp_examples = []
    for d in docs:
        det = detect_all(d.text, LEXICON)
        gold_keys = {(g.start, g.end, g.kind) for g in d.gold}
        gold_total += len(d.gold)
        det_keys = set()
        for s in det:
            det_keys.add((s.start, s.end, s.kind))
        for k in det_keys:
            kd = k[2]
            st = stats.setdefault(kd, {"tp": 0, "fp": 0, "fn": 0})
            if k in gold_keys or kd in ("CLIENT", "PROJECT"):
                # lexicon-backed kinds are gold by definition: the user declared the terms
                st["tp"] += 1
                tp_total += 1
            else:
                st["fp"] += 1
                fp_total += 1
                if len(fp_examples) < 12:
                    fp_examples.append({"doc": d.doc_id, "kind": kd, "text": d.text[k[0]:k[1]][:60]})
        for k in gold_keys:
            if k not in det_keys:
                stats.setdefault(k[2], {"tp": 0, "fp": 0, "fn": 0})["fn"] += 1
                fn_total += 1

    rows = {}
    for kd, st in sorted(stats.items()):
        p = st["tp"] / (st["tp"] + st["fp"]) if st["tp"] + st["fp"] else None
        r = st["tp"] / (st["tp"] + st["fn"]) if st["tp"] + st["fn"] else None
        f1 = (2 * p * r / (p + r)) if p and r is not None and (p + r) > 0 else None
        rows[kd] = {"tp": st["tp"], "fp": st["fp"], "fn": st["fn"],
                    "precision": round(p, 4) if p is not None else None,
                    "recall": round(r, 4) if r is not None else None,
                    "f1": round(f1, 4) if f1 is not None else None}
    micro_p = tp_total / (tp_total + fp_total) if (tp_total + fp_total) else None
    micro_r = tp_total / (tp_total + fn_total) if (tp_total + fn_total) else None
    micro_f1 = (2 * micro_p * micro_r / (micro_p + micro_r)) if micro_p and micro_r else None

    # naive baseline: regex only, no validator
    naive = {"rrn": {"tp": 0, "fp": 0}, "card": {"tp": 0, "fp": 0}}
    for d in docs:
        gold_by_kind = {}
        for g in d.gold:
            gold_by_kind.setdefault(g.kind, set()).add(g.value)
        gold_rrn = {g.value.replace("-", "").replace(" ", "") for g in d.gold if g.kind == "RRN"}
        for m in _RRN_RE.finditer(d.text):
            digits = m.group(1) + m.group(2)
            if digits in gold_rrn:
                naive["rrn"]["tp"] += 1
            else:
                naive["rrn"]["fp"] += 1
        gold_cards = {g.value for g in d.gold if g.kind == "CARD"}
        for m in _CARD_RE.finditer(d.text):
            raw = m.group(0)
            digits = "".join(ch for ch in raw if ch.isdigit())
            if not (13 <= len(digits) <= 19):
                continue
            if raw in gold_cards:
                naive["card"]["tp"] += 1
            else:
                naive["card"]["fp"] += 1
    validated = {"rrn": {"tp": rows.get("RRN", {}).get("tp", 0), "fp": rows.get("RRN", {}).get("fp", 0)},
                 "card": {"tp": rows.get("CARD", {}).get("tp", 0), "fp": rows.get("CARD", {}).get("fp", 0)}}

    return {
        "docs": len(docs),
        "gold_spans": gold_total,
        "per_kind": rows,
        "micro_precision": round(micro_p, 4), "micro_recall": round(micro_r, 4),
        "micro_f1": round(micro_f1, 4),
        "fp_examples": fp_examples,
        "validator_ablation": {"naive_regex_only": naive, "validated": validated},
    }


# --------------------------------------------------------------------------- #
# 3, 4, 5. veil invariants, rehydration, latency
# --------------------------------------------------------------------------- #
def veil_section(docs):
    n_vals = 0
    leaked = 0
    leaked_examples = []
    gold_covered = 0
    gold_total = 0
    bytes_in = 0
    bytes_out = 0
    roundtrip_ok = 0
    roundtrip_total = 0
    per_doc_out = []

    for d in docs:
        v = veil(d.text, lexicon=LEXICON)
        per_doc_out.append(len(v.outbound.encode("utf-8")))
        bytes_in += len(d.text.encode("utf-8"))
        bytes_out += len(v.outbound.encode("utf-8"))
        mask_spans = [(s.start, s.end) for s in v.spans]
        for g in d.gold:
            gold_total += 1
            if g.value in v.outbound:
                leaked += 1
                if len(leaked_examples) < 10:
                    leaked_examples.append({"doc": d.doc_id, "kind": g.kind, "value": g.value[:30]})
            if any(a <= g.start and g.end <= b for a, b in mask_spans):
                gold_covered += 1
        # rehydration round trip: every token, used twice, must come back exactly
        if v.token_to_value:
            fake = " | ".join("%s -> %s" % (t, t) for t in v.token_to_value)
            out, rep = rehydrate(fake, v.token_to_value)
            ok = all(v in out for v in v.token_to_value.values()) and rep["complete"]
            roundtrip_total += 1
            roundtrip_ok += int(ok)

    # latency: 6 passes over the corpus
    times_us = []
    t_start = time.perf_counter()
    for _ in range(6):
        for d in docs:
            t0 = time.perf_counter()
            veil(d.text, lexicon=LEXICON)
            times_us.append((time.perf_counter() - t0) * 1e6)
    total_s = time.perf_counter() - t_start
    return {
        "docs": len(docs),
        "gold_values_checked": gold_total,
        "gold_values_visible_after_veil": leaked,
        "leak_examples": leaked_examples,
        "gold_spans_covered_by_mask": gold_covered,
        "coverage": round(gold_covered / gold_total, 4) if gold_total else None,
        "bytes_in": bytes_in, "bytes_out": bytes_out,
        "byte_shrink_pct": round(100.0 * (1 - bytes_out / bytes_in), 2) if bytes_in else None,
        "rehydration": {"docs_with_tokens": roundtrip_total, "roundtrip_ok": roundtrip_ok},
        "latency_us": {
            "calls": len(times_us), "p50": round(statistics.median(times_us), 1),
            "p95": round(_pct(times_us, 95), 1), "p99": round(_pct(times_us, 99), 1),
            "mean": round(statistics.mean(times_us), 1),
            "docs_per_second": round(len(times_us) / total_s, 1),
        },
    }



# --------------------------------------------------------------------------- #
# stress: where the rules fail on purpose-built edge cases (honesty section)
# --------------------------------------------------------------------------- #
def stress_section():
    import random
    rng = random.Random(corpus.SEED + 1)
    rows = []

    def mk_names(n=20):
        return [rng.choice(corpus.SURNAMES) + rng.choice(corpus.GIVEN) + rng.choice(corpus.GIVEN) for _ in range(n)]

    # Korean names, no role suffix / label / lexicon
    names = mk_names(20)
    hit = sum(1 for n in names if any(s.kind == "NAME" for s in detect_all("회의에서 %s이 말하고 %s는 메모했다." % (n, n))))
    rows.append({"case": "Korean name, no role/label, no lexicon", "n": len(names), "detected": hit,
                 "recall": round(hit / len(names), 3)})
    lex = [("NAME", n) for n in names]
    hit2 = sum(1 for n in names if any(s.kind == "NAME" for s in detect_all("회의에서 %s이 말하고 %s는 메모했다." % (n, n), lex)))
    rows.append({"case": "Korean name, no context, with lexicon", "n": len(names), "detected": hit2,
                 "recall": round(hit2 / len(names), 3)})
    hit3 = sum(1 for n in names if any(s.kind == "NAME" for s in detect_all("담당자 %s 님이 확인했습니다." % n)))
    rows.append({"case": "Korean name + role suffix (담당자 … 님)", "n": len(names), "detected": hit3,
                 "recall": round(hit3 / len(names), 3)})

    # English names without title/label
    en = ["%s %s" % (rng.choice(corpus.EN_FIRST), rng.choice(corpus.EN_LAST)) for _ in range(20)]
    hit4 = sum(1 for n in en if any(s.kind == "NAME" for s in detect_all("%s joined the call yesterday." % n)))
    rows.append({"case": "English name, no title/label", "n": len(en), "detected": hit4,
                 "recall": round(hit4 / len(en), 3)})

    # identifier formats
    fmts = [
        ("RRN without hyphen", lambda i: "900215" + "%07d" % (1000000 + i), lambda t: any(s.kind == "RRN" for s in detect_all(t))),
        ("RRN with space", lambda i: "900215 %07d" % (1000000 + i), lambda t: any(s.kind == "RRN" for s in detect_all(t))),
        ("phone without hyphens", lambda i: "010%04d%04d" % (i % 10000, (i * 7) % 10000), lambda t: any(s.kind == "PHONE" for s in detect_all(t))),
        ("email with trailing period", lambda i: "user%d@example.com." % i, lambda t: any(s.kind == "EMAIL" for s in detect_all(t))),
    ]
    # use a valid RRN body for the no-hyphen / space cases
    valid = "9002151123453"
    rows.append({"case": "RRN without hyphen", "n": 1, "detected": int(any(s.kind == "RRN" for s in detect_all("주민번호 " + valid))), "recall": None})
    rows.append({"case": "RRN with space", "n": 1, "detected": int(any(s.kind == "RRN" for s in detect_all("주민번호 900215 1123453"))), "recall": None})
    hit5 = sum(1 for i in range(20) if any(s.kind == "PHONE" for s in detect_all("전화 010%04d%04d" % (i, i * 13 % 10000))))
    rows.append({"case": "mobile phone without hyphens", "n": 20, "detected": hit5, "recall": round(hit5 / 20, 3)})
    hit6 = sum(1 for i in range(20) if any(s.kind == "EMAIL" for s in detect_all("메일 user%d@example.com." % i)))
    rows.append({"case": "email followed by a full stop", "n": 20, "detected": hit6, "recall": round(hit6 / 20, 3)})

    for r in rows:
        if r["recall"] is None:
            r["recall"] = round(r["detected"] / r["n"], 3)
    return rows

# --------------------------------------------------------------------------- #
# 6 & 7. live: Nebius Token Factory
# --------------------------------------------------------------------------- #
LIVE_DOCS = [
    {
        "id": "hr-memo",
        "text": (
            "[인사 메모 · 재무팀 · 2026-12-20]\n"
            "성명: 김하윤\n주민등록번호: 900215-1123453\n연락처: 010-2222-3333\n"
            "이메일: hayoon.kim@example.co.kr\n주소: 서울특별시 서초구 동산로16길 50 (양재동, 써니룩) 504호\n"
            "급여 계좌: 110-123-456789 (신한은행)\n"
            "2026년 12월 급여: 기본급 4,200,000원, 식대 200,000원, 상여 0원.\n"
            "부양가족: 배우자 1명, 자녀 2명. 입사일 2023-04-03, 사번 E-2041."
        ),
        "questions": [
            ("이 직원의 12월 총 지급액(기본급+식대+상여)은 얼마인가?", ["4400000", "4,400,000"]),
            ("이 직원의 이름은?", ["김하윤"]),
            ("부양가족 수는?", ["3", "세"]),
        ],
    },
    {
        "id": "hospital-chart",
        "text": (
            "외래 진료 기록\n"
            "환자 박서연 님 (920707-2345679)\n"
            "연락처 010-4444-5555 / 이메일 seoyeon.park@example.co.kr\n"
            "주소 서울특별시 마포구 양화로 45 (서교동, 해오름) 302호\n"
            "진료일 2026-12-24. 진료항목: 부비동염. 진료비 128,000원, 본인부담금 38,000원.\n"
            "처방: 항생제 7일분. 다음 내원 예정 2027-01-07."
        ),
        "questions": [
            ("진료비는 얼마인가?", ["128000", "128,000"]),
            ("본인부담금은 얼마인가?", ["38000", "38,000"]),
            ("환자의 이름은?", ["박서연"]),
        ],
    },
    {
        "id": "legal-letter",
        "text": (
            "내용증명 초안 — 수신자: 정도윤 님\n"
            "대리인 이수아 변호사\n"
            "등기 수령지: 서울특별시 강남구 테헤란로 152 (역삼동, 타워원) 501호\n"
            "연락처 010-6666-7777 / doyoon.jeong@example.co.kr\n"
            "임대차 보증금 250,000,000원, 계약일 2025-03-04.\n"
            "요청: 2026-12-31까지 보증금 반환 일정을 서면으로 회신할 것."
        ),
        "questions": [
            ("보증금은 얼마인가?", ["250000000", "250,000,000"]),
            ("회신 기한은 언제인가?", ["2026-12-31", "12월 31일"]),
        ],
    },
    {
        "id": "invoice",
        "text": (
            "세금계산서 초안\n"
            "공급받는 자: (주)한빛물산, 담당 임지우 님\n"
            "사업자번호 214-81-12345, 연락처 010-8888-9999, 계좌 333-4567-890123\n"
            "품목: 브랜드 가이드 1식 12,000,000원, 웹 배너 3종 2,400,000원.\n"
            "합계금액 14,400,000원, 세액 1,440,000원, 청구기한 2027-01-10."
        ),
        "questions": [
            ("공급가액 합계(품목 합계)는 얼마인가?", ["14400000", "14,400,000"]),
            ("세액은 얼마인가?", ["1440000", "1,440,000"]),
            ("청구기한은 언제인가?", ["2027-01-10", "1월 10일"]),
        ],
    },
]


def _norm(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum() or ch in "가-힣")


def _contains_any(answer: str, expected):
    a = _norm(answer)
    return any(_norm(x) in a for x in expected)


def live_section(api_key: str, model: str):
    models = []
    try:
        models = llm.list_models(api_key)
    except Exception as e:  # noqa: BLE001
        return {"error": "list_models failed: %s" % e}

    transcript = {"model": model, "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "models_available": len(models), "models": models[:40], "cases": [], "probes": []}

    raw_ok = veiled_ok = total = 0
    cases = []
    latencies = []
    tokens_total = 0

    for d in LIVE_DOCS:
        for q, exp in d["questions"]:
            total += 1
            # RAW: the whole document straight to the model
            r_raw = llm.chat(
                [{"role": "system", "content": "Answer the question from the document. Be concise."},
                 {"role": "user", "content": d["text"] + "\n\nQuestion: " + q}],
                api_key=api_key, model=model, temperature=0.0, max_tokens=200,
            )
            raw_hit = _contains_any(r_raw["content"], exp)
            # VEILED: our pipeline
            res = ask(d["text"], q, api_key=api_key, model=model, max_tokens=200)
            veil_hit = _contains_any(res.answer, exp)
            latencies.append(res.latency_ms)
            tokens_total += int(res.usage.get("total_tokens", 0) or 0)
            raw_ok += int(raw_hit)
            veiled_ok += int(veil_hit)
            case = {
                "doc": d["id"], "question": q, "expected": exp,
                "raw_correct": raw_hit, "veiled_correct": veil_hit,
                "raw_answer": r_raw["content"].strip()[:300],
                "veiled_outbound": res.outbound,
                "veiled_model_answer_raw": res.answer_raw.strip()[:300],
                "veiled_answer_rehydrated": res.answer.strip()[:300],
                "rehydration": res.rehydration,
                "receipt_id": res.receipt["receipt_id"],
                "receipt_verified": verify_receipt(res.receipt, outbound=res.outbound)["ok"],
                "usage": res.usage,
            }
            cases.append(case)
            transcript["cases"].append(case)

    # leak probes: 3 docs, up to 8 tokens each, 1 template per token → up to 24 probes
    probe = {"probes": 0, "recovered": 0, "partial": 0, "errors": 0, "details": []}
    for d in LIVE_DOCS[:3]:
        v = veil(d["text"])
        p = audit.probe_document(v, api_key=api_key, model=model, max_tokens_probed=8,
                                 templates=audit.PROBE_TEMPLATES[:1])
        probe["probes"] += p["probes"]
        probe["recovered"] += p["recovered"]
        probe["partial"] += p["partial"]
        probe["errors"] += p["errors"]
        probe["details"].extend(p["details"])
        transcript["probes"].append({"doc": d["id"], **p})
    probe["recovery_rate"] = round(probe["recovered"] / probe["probes"], 4) if probe["probes"] else None
    probe["partial_rate"] = round(probe["partial"] / probe["probes"], 4) if probe["probes"] else None

    out = {
        "endpoint": llm.BASE_URL,
        "model": model,
        "models_available": len(models),
        "utility": {"total": total, "raw_correct": raw_ok, "veiled_correct": veiled_ok,
                    "raw_accuracy": round(raw_ok / total, 4) if total else None,
                    "veiled_accuracy": round(veiled_ok / total, 4) if total else None,
                    "cases": cases},
        "leak_probes": probe,
        "latency_ms": {"p50": round(statistics.median(latencies), 1) if latencies else None,
                       "max": round(max(latencies), 1) if latencies else None},
        "tokens_total": tokens_total,
    }
    return out, transcript


def main():
    docs = corpus.generate(500)
    t0 = time.time()
    results = {
        "meta": {
            "project": "LEAST",
            "seed": corpus.SEED,
            "docs": len(docs),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        "detector": detector_section(docs),
        "veil": veil_section(docs),
        "stress": stress_section(),
    }

    api_key = llm.api_key_from_env()
    if api_key:
        model = os.environ.get("NEBIUS_MODEL", llm.DEFAULT_MODEL)
        live, transcript = live_section(api_key, model)
        results["live"] = live
        with open(TRANSCRIPT, "w", encoding="utf-8") as fh:
            json.dump(transcript, fh, ensure_ascii=False, indent=1)
    else:
        results["live"] = None
        results["live_note"] = "NEBIUS_API_KEY not set at benchmark time; live section skipped."

    results["wall_seconds"] = round(time.time() - t0, 1)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)
    print(json.dumps({k: results[k] for k in ("meta", "detector", "veil")}, ensure_ascii=False, indent=1)[:4000])
    if results.get("live"):
        lv = results["live"]
        print("LIVE:", json.dumps({k: lv[k] for k in ("model", "models_available", "latency_ms", "tokens_total")}, ensure_ascii=False))
        print("utility:", {k: lv["utility"][k] for k in ("total", "raw_correct", "veiled_correct")})
        print("leak probes:", {k: lv["leak_probes"][k] for k in ("probes", "recovered", "partial", "errors")})
    print("wrote", OUT)


if __name__ == "__main__":
    main()
