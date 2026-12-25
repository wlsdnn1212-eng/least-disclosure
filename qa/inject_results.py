#!/usr/bin/env python3
"""Inject bench/results.json into single.html between RESULTS_START / RESULTS_END."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, "single.html")
RES = os.path.join(ROOT, "bench", "results.json")
A, B = "/*RESULTS_START*/", "/*RESULTS_END*/"


def main():
    with open(RES, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    with open(HTML, "r", encoding="utf-8") as fh:
        html = fh.read()
    i, j = html.index(A) + len(A), html.index(B)
    html = html[:i] + blob + html[j:]
    with open(HTML, "w", encoding="utf-8") as fh:
        fh.write(html)
    print("injected", len(blob), "chars into", HTML)


if __name__ == "__main__":
    main()
