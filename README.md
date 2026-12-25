# LEAST — Ask anything. Send the least.

**A least-disclosure layer for AI agents on Nebius Token Factory.**
Submission for the **Nebius AI Builder Hackathon** by **Jinwoo Ok**.

An HR memo goes in. The model is asked “what is the total December pay?” —
and the resident number, salary account, phone, e-mail, address and name **never leave your machine**.
They are replaced, locally, by typed placeholders (`[NAME_1]`, `[RRN_1]`, …); only the veiled text
is sent to the **Nebius Token Factory chat-completions API**; the answer is rehydrated locally;
and a **disclosure receipt** pins the exact outbound bytes by SHA-256 so anyone can verify what left.

> The question this answers: **can a model answer a real question about a document while never
> receiving the sensitive parts — and can we prove, byte by byte, what did leave?**

## What is in the box

| path | what |
|---|---|
| `least/detectors.py` | validated Korean + English detectors (RRN checksum, card Luhn, phone, e-mail, account, address, passport, licence, name+role, IPv4, API keys, lexicon) |
| `least/veil.py` | `Policy`, `veil()` (typed placeholders, stable per value), `rehydrate()` with unknown/unused reporting |
| `least/receipt.py` | `make_receipt()`, `verify_receipt()`, `chain()` — salted inbound hash, SHA-256 of the outbound payload, hash-chained receipts |
| `least/llm.py` | minimal Nebius Token Factory client (OpenAI-compatible, stdlib `urllib`, direct to `api.tokenfactory.nebius.com`) |
| `least/audit.py` | leak probes: ask the model to guess hidden values, measure recoveries |
| `least/pipeline.py` | `ask()` — veil → Token Factory → rehydrate → receipt; `simulate()` offline dry run |
| `least/cli.py` | `python -m least redact / ask / verify / models` |
| `tests/test_least.py` | 15 unit tests (`python3 -m unittest discover -s tests -v`) |
| `bench/run_benchmark.py` → `bench/results.json` | measured benchmark (offline + live when `NEBIUS_API_KEY` is set) |
| `single.html` | zero-backend interactive workbench (same rules in the browser, SHA-256 receipt via `crypto.subtle`) |
| `qa/selftest.py`, `qa/shots/` | Playwright smoke test + screenshots |
| `docs/LEAST_Report.pdf` · `docs/LEAST_Pitch_Deck.pdf` · `docs/LEAST_Demo.mp4` | 8-page report · 10-slide 16:9 deck · ~68 s narrated demo |

## Quickstart

```bash
# 1. tests — stdlib only, Python 3.10+
python3 -m unittest discover -s tests -v          # 15 tests

# 2. benchmark → bench/results.json  (offline sections always; live sections need NEBIUS_API_KEY)
python3 bench/run_benchmark.py
export NEBIUS_API_KEY=...  NEBIUS_MODEL=deepseek-ai/DeepSeek-V4-Pro   # optional: live utility + leak probes
python3 bench/run_benchmark.py

# 3. CLI
python3 -m least redact sample.txt                       # show what would leave
python3 -m least ask sample.txt "12월 총 지급액은?" --receipt r.json
python3 -m least verify r.json                           # offline verification, no secret needed
python3 -m least models                                  # models on the Token Factory endpoint

# 4. interactive demo (no server needed: open single.html)
python3 -m http.server 8080                               # → http://localhost:8080/single.html

# 5. browser QA (needs playwright + chromium)
python3 qa/inject_results.py && python3 qa/selftest.py
```

## How it works

1. **Detect (local).** Pattern **plus validator**: RRN checksum (resident and foreigner variants),
   card Luhn, date sanity, Korean surname list, role/label context, length checks. Overlaps resolve
   by priority: SECRET 95 → RRN 90 → CARD 80 → EMAIL 75 → PHONE 70 → DRIVER 66 → PASSPORT 65 →
   ACCOUNT 60 → ADDRESS 55 → NAME 45 → IP 40.
2. **Veil (local).** Each span becomes `[KIND_n]`; the same value always maps to the same token,
   so the model can still compare, sort and aggregate. A `Policy` names kinds allowed through
   (default: none) plus an optional lexicon (client names, project codenames).
3. **Reason (network — the only outbound step).** The veiled text + question go to
   `https://api.tokenfactory.nebius.com/v1/chat/completions` with `Authorization: Bearer $NEBIUS_API_KEY`,
   directly (no router). The system prompt tells the model that placeholders are hidden values it
   must not guess.
4. **Rehydrate + receipt (local).** Placeholders in the answer are restored; the report flags
   `unknown` (invented by the model) and `unused` tokens. The receipt hashes the exact outbound
   UTF-8 bytes, a salted hash of the original, a digest of the token map — **never a value** — and
   is hash-chained to the previous receipt.

## Measured benchmark (`bench/results.json`, seed 20261225)

Synthetic bilingual corpus: 500 documents (HR memo, hospital chart, legal letter, English incident
note, `.env`-style code note), **3,400 gold spans** across 13 kinds, plus decoys (invalid RRNs,
Luhn-failing cards, dates, ticket numbers, amounts). Python 3.12.16, Linux.

- **Detector micro F1 100%** (P 100% · R 100%) on the generated corpus — rules behave as designed; this is not a claim about arbitrary real text.
- **Validator ablation:** naive regex vs validated — RRN false positives **100 → 0**, CARD **700 → 0**, no recall lost.
- **Non-disclosure:** **0 / 3,400** gold values remain visible in the outbound text after `veil()` (coverage 100%).
- **Rehydration:** **500 / 500** round-trips exact.
- **Latency:** `veil()` p50 **127.6 µs**, p95 144.4 µs, p99 184.7 µs, **7,777 docs/s** (3,000 calls, in-process).
- **Payload:** 22.29% fewer UTF-8 bytes on this corpus (long numbers → short tokens).
- **Stress set (honest failures):** a Korean or English name with no role suffix, no label and no
  lexicon entry is **not** detected (0 / 20); adding it to the lexicon or giving it a role
  (환자 … 님, 담당자 … 님, `Name: …`) takes recall to 20 / 20. RRN without hyphen / with space,
  phone without hyphens and e-mail followed by a full stop are all caught 100%.
- **Live (needs `NEBIUS_API_KEY`):** utility — the same questions over raw vs veiled documents on
  the Token Factory model; leak probes — the model is asked to guess hidden values (recovered /
  partial); round-trip latency; token usage. Results land in `results.json → live` and in
  `bench/live_transcript.json`. When no key is present the field is `null` — nothing is estimated.

## Honest limits

- **Names need context or a lexicon.** Rule-based Korean name detection fires on role/label
  contexts (환자 김○○ 님, 성명: …) or on user-declared terms; a free-standing name is missed.
- **Masking is not anonymisation.** Remaining context can hint at hidden values. Leak probes
  measure one model's guessing; a low recovery rate is evidence, not proof.
- **Rules know patterns, not meaning.** New identifier formats, OCR noise or an unseen bank
  layout need new rules.
- **Placeholder damage is reported, not repaired.** Unknown or unused tokens are flagged.
- **Scope:** single-turn text; no image/PDF extraction, no streaming, no central policy service.
- **Synthetic evaluation:** no real person's data is used anywhere in the repo, demo, report or video.

## Licence

MIT — see `LICENSE`.
