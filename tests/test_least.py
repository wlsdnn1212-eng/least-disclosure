# -*- coding: utf-8 -*-
import json
import unittest

from least.detectors import _rrn_check, luhn_check_digit, luhn_valid, detect_all
from least.pipeline import simulate
from least.receipt import GENESIS, chain, make_receipt, outbound_hash, verify_receipt
from least.veil import Policy, rehydrate, veil


def make_rrn(birth="900215", gender="1", serial="12345"):
    body = birth + gender + serial  # 12 digits
    weights = (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)
    s = sum(int(body[i]) * weights[i] for i in range(12))
    chk = (11 - s % 11) % 10
    return body + str(chk)


GOOD_RRN = make_rrn()
BAD_RRN = GOOD_RRN[:-1] + str((int(GOOD_RRN[-1]) + 1) % 10)
GOOD_CARD = "4111 1111 1111" + "1111"
BAD_CARD = "4111 1111 1111 1112"


class DetectorTests(unittest.TestCase):
    def test_rrn_valid_and_invalid(self):
        ok, variant = _rrn_check(GOOD_RRN)
        self.assertTrue(ok)
        self.assertEqual(variant, "rrn")
        ok2, _ = _rrn_check(BAD_RRN)
        self.assertFalse(ok2)
        text = "주민등록번호 %s-%s, 그리고 %s-%s (가짜)" % (
            GOOD_RRN[:6], GOOD_RRN[6:], BAD_RRN[:6], BAD_RRN[6:])
        spans = [s for s in detect_all(text) if s.kind == "RRN"]
        self.assertEqual(len(spans), 1)
        self.assertEqual("".join(ch for ch in spans[0].value if ch.isdigit()), GOOD_RRN)

    def test_card_luhn(self):
        self.assertTrue(luhn_valid("4111111111111111"))
        self.assertFalse(luhn_valid("4111111111111112"))
        self.assertEqual(luhn_check_digit("411111111111111"), "1")
        spans = [s for s in detect_all("카드 %s / 가짜 %s" % (GOOD_CARD, BAD_CARD)) if s.kind == "CARD"]
        self.assertEqual(len(spans), 1)

    def test_phone_email_account(self):
        text = ("연락처 010-1234-5678, 사무실 02-555-0199, 메일 minji.kim@example.com, "
                "입금 계좌 110-123-456789")
        kinds = [s.kind for s in detect_all(text)]
        self.assertEqual(kinds.count("PHONE"), 2)
        self.assertEqual(kinds.count("EMAIL"), 1)
        self.assertEqual(kinds.count("ACCOUNT"), 1)

    def test_passport_driver(self):
        text = "여권 M12345678, 운전면허 11-22-123456-78"
        kinds = {s.kind for s in detect_all(text)}
        self.assertIn("PASSPORT", kinds)
        self.assertIn("DRIVER", kinds)

    def test_address_and_name_context(self):
        text = "서울특별시 서초구 동산로16길 50 (양재동, 써니룩) 504호에 사는 김민수 과장과 박서연 님"
        spans = detect_all(text)
        kinds = [s.kind for s in spans]
        self.assertIn("ADDRESS", kinds)
        self.assertIn("NAME", kinds)
        names = {s.value for s in spans if s.kind == "NAME"}
        self.assertIn("김민수", names)
        self.assertIn("박서연", names)

    def test_stopword_not_name(self):
        spans = detect_all("고객님께 안내드립니다. 담당자님 확인 부탁드립니다.")
        self.assertEqual([s for s in spans if s.kind == "NAME"], [])

    def test_secret_detection(self):
        text = "key sk-abcdefghijklmnopqrstuvwx and ghp_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa and Bearer abcdefghijklmnopqrstuvwxyz123456"
        kinds = [s.kind for s in detect_all(text)]
        self.assertEqual(kinds.count("SECRET"), 3)

    def test_lexicon(self):
        text = "한빛물산과 오로라 프로젝트 계약"
        spans = detect_all(text, lexicon=[("CLIENT", "한빛물산"), ("PROJECT", "오로라")])
        self.assertEqual([s.kind for s in spans], ["CLIENT", "PROJECT"])


class VeilTests(unittest.TestCase):
    TEXT = ("환자 %s 님(%s) 연락처 010-2222-3333, 계좌 110-123-456789, "
            "메일 %s, 주소 서울특별시 서초구 동산로16길 50 (양재동, 써니룩) 504호. "
            "동일 번호 010-2222-3333 재기재." % (GOOD_RRN, GOOD_RRN[:6] + "-" + GOOD_RRN[6:], "minji.kim@example.com"))

    def test_veil_hides_every_value(self):
        v = veil(self.TEXT)
        for sp in v.spans:
            self.assertNotIn(sp.value, v.outbound)
        self.assertIn("[RRN_1]", v.outbound)
        self.assertIn("[PHONE_1]", v.outbound)

    def test_same_value_same_token(self):
        v = veil(self.TEXT)
        self.assertEqual(v.outbound.count("[RRN_1]"), 1)
        self.assertEqual(v.outbound.count("[PHONE_1]"), 2)

    def test_policy_allow(self):
        v = veil(self.TEXT, Policy("allow-email", allow=frozenset({"EMAIL"})))
        self.assertIn("minji.kim@example.com", v.outbound)
        self.assertNotIn(GOOD_RRN, v.outbound)
        self.assertEqual(len(v.allowed), 1)

    def test_rehydrate_roundtrip_and_report(self):
        v = veil(self.TEXT)
        answer = "환자 [RRN_1]의 전화는 [PHONE_1]이며 [EMAIL_1]로 연락. 모르는 [RRN_9]."
        out, rep = rehydrate(answer, v.token_to_value)
        self.assertIn(GOOD_RRN, out)
        self.assertIn("010-2222-3333", out)
        self.assertEqual(rep["unknown"], ["[RRN_9]"])
        self.assertEqual(rep["restored"], 3)
        self.assertFalse(rep["complete"])


class ReceiptTests(unittest.TestCase):
    def test_receipt_verify_and_tamper(self):
        v = veil(VeilTests.TEXT)
        r = make_receipt(original=VeilTests.TEXT, outbound=v.outbound, counts=v.counts,
                         token_to_value=v.token_to_value, policy_id="minimal-v1",
                         model="deepseek-ai/DeepSeek-V4-Pro", usage={"total_tokens": 42})
        rep = verify_receipt(r, outbound=v.outbound, original=VeilTests.TEXT)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(outbound_hash(v.outbound), r["outbound_sha256"])
        # tamper outbound
        rep2 = verify_receipt(r, outbound=v.outbound + " ")
        self.assertFalse(rep2["ok"])
        self.assertIn("outbound_hash_mismatch", rep2["errors"])
        # tamper receipt
        r2 = dict(r)
        r2["policy_id"] = "other"
        self.assertFalse(verify_receipt(r2)["ok"])
        # receipt never contains a secret
        blob = json.dumps(r, ensure_ascii=False)
        self.assertNotIn(GOOD_RRN, blob)
        self.assertNotIn("010-2222-3333", blob)

    def test_chain(self):
        v = veil(VeilTests.TEXT)
        r1 = make_receipt(original=VeilTests.TEXT, outbound=v.outbound, counts=v.counts,
                          token_to_value=v.token_to_value, policy_id="minimal-v1", model="m")
        r2 = make_receipt(original=VeilTests.TEXT, outbound=v.outbound + "!", counts=v.counts,
                          token_to_value=v.token_to_value, policy_id="minimal-v1", model="m",
                          prev_hash=r1["hash"])
        self.assertTrue(chain([r1, r2])["ok"])
        self.assertFalse(chain([r1, dict(r2, prev_hash=GENESIS)])["ok"])


class PipelineSimTests(unittest.TestCase):
    def test_simulate(self):
        res = simulate(VeilTests.TEXT, "환자의 연락처는?")
        self.assertEqual(res.mode, "simulated")
        self.assertIn(GOOD_RRN, res.answer)          # rehydrated locally
        self.assertNotIn(GOOD_RRN, res.outbound)     # never sent
        self.assertTrue(verify_receipt(res.receipt, outbound=res.outbound,
                                       original=VeilTests.TEXT)["ok"])


class LivePathTests(unittest.TestCase):
    """Exercise the Token Factory code path with a mocked transport (no network)."""

    def test_chat_request_and_parsing(self):
        import least.llm as L
        seen = {}

        def fake(url, api_key, payload=None, timeout=90):
            seen["url"] = url
            seen["key"] = api_key
            seen["payload"] = payload
            return {"id": "req-1", "model": "test/model",
                    "choices": [{"message": {"content": "answer [NAME_1]"}}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}}

        orig = L._request
        try:
            L._request = fake
            r = L.chat([{"role": "user", "content": "hi"}], api_key="k", model="test/model", max_tokens=50)
        finally:
            L._request = orig
        self.assertTrue(seen["url"].endswith("/chat/completions"))
        self.assertEqual(seen["key"], "k")
        self.assertEqual(seen["payload"]["model"], "test/model")
        self.assertEqual(r["content"], "answer [NAME_1]")
        self.assertEqual(r["request_id"], "req-1")
        self.assertEqual(r["usage"]["total_tokens"], 8)

    def test_ask_pipeline_with_mocked_model(self):
        import least.llm as L
        from least.pipeline import ask
        sent = {}

        def fake_chat(messages, **kw):
            sent["messages"] = messages
            return {"content": "번호는 [RRN_1]이고 합계는 4,400,000원입니다.",
                    "usage": {"total_tokens": 42}, "request_id": "req-2",
                    "model": kw.get("model", "test/model"), "latency_ms": 12.3, "raw": {}}

        orig = L.chat
        try:
            L.chat = fake_chat
            res = ask(VeilTests.TEXT, "총액은?", api_key="k", model="test/model")
        finally:
            L.chat = orig
        joined = " ".join(m["content"] for m in sent["messages"])
        self.assertNotIn(GOOD_RRN, joined)          # never sent
        self.assertIn("[RRN_1]", joined)
        self.assertIn(GOOD_RRN, res.answer)          # rehydrated locally
        self.assertTrue(res.rehydration["complete"])
        self.assertTrue(verify_receipt(res.receipt, outbound=res.outbound, original=VeilTests.TEXT)["ok"])
        self.assertEqual(res.receipt["usage"]["total_tokens"], 42)
        self.assertEqual(res.request_id, "req-2")

    def test_leak_probe_helpers(self):
        from least.audit import _norm, _partial
        self.assertTrue(_partial("my guess: 900215-1123453", "900215-1123453"))
        self.assertFalse(_partial("0000000", "900215-1123453"))
        self.assertEqual(_norm("900215-1123453"), "9002151123453")


if __name__ == "__main__":
    unittest.main()
