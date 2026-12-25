#!/usr/bin/env python3
"""Headless QA for LEAST single.html: detectors, veil, rehydrate, SHA-256 receipt,
benchmark table, 0 console errors, no horizontal overflow, screenshots.

Usage: python3 qa/selftest.py
"""
import functools
import http.server
import os
import socketserver
import threading

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "qa", "shots")
CHROME = os.environ.get("CHROME_BIN") or "/workspace/.tools/chrome-headless-shell-linux64/chrome-headless-shell"
SHA_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=ROOT))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def main():
    os.makedirs(SHOTS, exist_ok=True)
    httpd, port = serve()
    url = "http://127.0.0.1:%d/single.html" % port
    errors = []
    with sync_playwright() as p:
        kw = {"executable_path": CHROME} if CHROME and os.path.exists(CHROME) else {}
        browser = p.chromium.launch(**kw)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url, wait_until="load")
        page.wait_for_timeout(700)
        page.screenshot(path=os.path.join(SHOTS, "01_hero.png"))

        # sha256 sanity vs hashlib
        h = page.evaluate("window.__leastSha256('abc')")
        assert h == SHA_ABC, "sha256('abc') = %s" % h

        # initial sample (hr) veiled on boot
        page.locator("#workbench").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        out = page.inner_text("#outbound")
        for needle in ["[NAME_1]", "[RRN_1]", "[PHONE_1]", "[EMAIL_1]", "[ADDRESS_1]", "[ACCOUNT_1]"]:
            assert needle in out, "missing %s in outbound" % needle
        for secret in ["900215-1123453", "010-2222-3333", "hayoon.kim@example.co.kr", "110-123-456789"]:
            assert secret not in out, "leaked %s into outbound" % secret
        assert "ACCOUNT" in page.inner_text("#withheld") and "RRN" in page.inner_text("#withheld")
        page.screenshot(path=os.path.join(SHOTS, "02_workbench_hr.png"))

        # receipt text populated + verify
        assert "LSR-" in page.inner_text("#rid")
        page.locator("#verify").click()
        page.wait_for_timeout(300)
        assert "VERIFIED" in page.inner_text("#vres") and "FAILED" not in page.inner_text("#vres"), page.inner_text("#vres")
        page.screenshot(path=os.path.join(SHOTS, "03_receipt_verified.png"))

        # tamper -> failed; restore -> verified
        page.locator("#tamper").click()
        page.wait_for_timeout(300)
        assert "VERIFICATION FAILED" in page.inner_text("#vres"), page.inner_text("#vres")
        page.screenshot(path=os.path.join(SHOTS, "04_receipt_tampered.png"))
        page.locator("#restore").click()
        page.wait_for_timeout(300)
        assert "VERIFIED" in page.inner_text("#vres") and "FAILED" not in page.inner_text("#vres")

        # run -> simulated answer, raw with placeholder, rehydrated locally with real name
        page.locator("#run").click()
        page.wait_for_timeout(300)
        raw = page.inner_text("#ans-raw")
        final = page.inner_text("#ans-final")
        assert "[NAME_1]" in raw, raw
        assert "김하윤" in final and "[NAME_1]" not in final, final
        page.screenshot(path=os.path.join(SHOTS, "05_answer.png"))

        # switch to hospital sample
        page.locator('.sample[data-sample="hospital"]').click()
        page.wait_for_timeout(300)
        out2 = page.inner_text("#outbound")
        assert "[RRN_1]" in out2 and "920707-2345678" not in out2
        page.locator("#run").click()
        page.wait_for_timeout(300)
        assert "박서연" in page.inner_text("#ans-final")

        # switch to invoice: lexicon CLIENT must veil 한빛물산
        page.locator('.sample[data-sample="invoice"]').click()
        page.wait_for_timeout(300)
        out3 = page.inner_text("#outbound")
        assert "[CLIENT_1]" in out3, out3
        assert "한빛물산" not in out3
        assert "임지우" in page.input_value("#doc")  # original stays in the left panel only
        page.screenshot(path=os.path.join(SHOTS, "06_invoice.png"))

        # switch to EN sample
        page.locator('.sample[data-sample="en"]').click()
        page.wait_for_timeout(300)
        out4 = page.inner_text("#outbound")
        assert "[NAME_1]" in out4 and "[SECRET_1]" in out4 and "[IP_1]" in out4, out4
        assert "Clara Bennett" not in out4 and "sk-demo" not in out4

        # benchmark section
        page.locator("#bench").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        rows = page.locator("#det-table tbody tr").count()
        assert rows >= 12, "expected >=12 detector rows, got %d" % rows
        assert "0 / " in page.inner_text("#bignums")
        page.screenshot(path=os.path.join(SHOTS, "07_bench.png"))
        page.locator("#how").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, "08_how.png"))
        page.locator("#limits").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, "09_limits.png"))

        # overflow checks
        for w, hgt in [(1440, 900), (390, 844)]:
            page.set_viewport_size({"width": w, "height": hgt})
            page.wait_for_timeout(300)
            sw = page.evaluate("document.documentElement.scrollWidth")
            cw = page.evaluate("document.documentElement.clientWidth")
            assert sw <= cw + 1, "overflow at %dpx: %d > %d" % (w, sw, cw)
            if w == 390:
                page.screenshot(path=os.path.join(SHOTS, "10_mobile.png"), full_page=True)

        browser.close()
    httpd.shutdown()
    assert not errors, "console errors: %s" % errors
    print("OK — veiled outbound, receipt verified/tampered/restored, rehydrated answer, 4 samples, bench rows=%d, 0 console errors" % rows)


if __name__ == "__main__":
    main()
