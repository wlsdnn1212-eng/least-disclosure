# AGENTS.md — how to run LEAST (for judges and other agents)

Core needs nothing beyond Python 3.10+ stdlib. `reportlab`, `pymupdf` and `playwright` are only needed to rebuild the
PDFs, render previews or run the browser QA.

## 1. Unit tests
```bash
python3 -m unittest discover -s tests -v
```
Expect: `Ran 18 tests ... OK`.

## 2. Benchmark (every number in the report, deck and demo)
```bash
python3 bench/run_benchmark.py                        # offline: detector, non-disclosure, latency, stress
NEBIUS_API_KEY=... python3 bench/run_benchmark.py     # + live: utility, leak probes, latency, tokens
```
Writes `bench/results.json` (and `bench/live_transcript.json` for the live run). Offline expectations:
detector micro F1 100% on the synthetic corpus, `gold_values_visible_after_veil = 0 / 3400`,
`rehydration 500 / 500`, `veil() p50 ≈ 128 µs`, validator ablation RRN 100 → 0 / CARD 700 → 0.
Seeds are fixed (20261225), so the offline numbers are reproducible.

## 3. The interactive demo
Open `single.html` directly (self-contained: CSS/JS/bench data inlined), or:
```bash
python3 -m http.server 8080      # → http://localhost:8080/single.html
```
Then: pick a sample → read “what the model sees” → **Veil & ask** → **Verify receipt** → **Tamper 1 character** → **Restore**.

## 4. Browser QA (optional)
```bash
python3 qa/inject_results.py     # copies bench/results.json into single.html
python3 qa/selftest.py           # needs playwright + Chromium (CHROME_BIN to point at one)
```
Expect: `OK — veiled outbound, receipt verified/tampered/restored, rehydrated answer, 4 samples, bench rows=13, 0 console errors`.

## 5. Rebuild docs (optional)
`../builders/build_report.py` and `../builders/build_deck.py` regenerate the PDFs with reportlab
(Inter fonts read from a local path at the top of `../builders/dr_pdf.py`; rendered PDFs are already in `docs/`).
`../video/make_frames.py` + `../video/make_video.py` rebuild the demo video from `single.html` + `voice.mp3`.

## CLI
```bash
python3 -m least redact sample.txt
python3 -m least ask sample.txt "12월 총 지급액은?" --receipt r.json
python3 -m least verify r.json
python3 -m least models
```

## Source map
- `least/detectors.py` — validated detectors (RRN checksum, Luhn, phone, e-mail, account, address, passport, licence, name+role, IPv4, secrets, lexicon)
- `least/veil.py` — `Policy`, `veil()`, `rehydrate()`
- `least/receipt.py` — `make_receipt()`, `verify_receipt()`, `chain()`
- `least/llm.py` — Nebius Token Factory client (stdlib `urllib`, direct to `api.tokenfactory.nebius.com`)
- `least/audit.py` — leak probes
- `least/pipeline.py` — `ask()` and offline `simulate()`
- `bench/corpus.py` — synthetic bilingual corpus generator (seed 20261225)
- `qa/selftest.py` — Playwright smoke test; `qa/shots/` screenshots
- `docs/` — report (8 pp), deck (10 slides), ~68 s demo video
