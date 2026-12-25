# -*- coding: utf-8 -*-
"""Synthetic bilingual corpus with exact gold annotation, fixed seed.

Everything is fake: names are random syllable combinations, identifiers are built
with valid checksums so they exercise the validators, and each document also carries
decoys (things that look like identifiers but are not personal data) so that false
positives are measured, not hidden.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

SEED = 20261225

SURNAMES = ["김", "이", "박", "최", "정", "강", "조", "윤", "장", "임", "한", "오", "서", "신",
            "권", "황", "안", "송", "홍", "유", "전", "고", "문", "양", "손", "배", "백", "허",
            "남", "심", "노", "하", "곽", "성", "차", "주", "우", "구", "민", "진", "지", "엄",
            "채", "원", "천", "방", "공", "현", "함", "변"]
GIVEN = ["민", "서", "준", "지", "우", "연", "하", "윤", "도", "현", "수", "아", "진", "영",
         "호", "은", "채", "원", "태", "성", "예", "나", "리", "빈", "담", "결", "솔", "람", "온", "안"]
ROLES = ["과장", "대리", "님", "팀장", "부장", "박사", "차장", "실장"]
EN_FIRST = ["Mina", "Daniel", "Sora", "Ethan", "Jiwon", "Clara", "Nolan", "Haeun", "Owen", "Yuna"]
EN_LAST = ["Park", "Kim", "Choi", "Reed", "Han", "Lopez", "Bennett", "Seo", "Morgan", "Yoon"]

DISTRICTS = ["서초구", "강남구", "송파구", "마포구", "종로구", "용산구", "분당구", "수지구"]
ROADS = ["동산로16길", "테헤란로", "도산대로8길", "양재천로", "올림픽로", "월드컵로"]
ROAD_PLACE = [("양재동", "써니룩"), ("역삼동", "타워원"), ("삼성동", "파크빌"), ("서교동", "해오름")]
STREETS_EN = ["Market St", "Oak Avenue", "Pine Road", "Lake Drive", "Baker Street", "Mill Lane"]
BANKS = ["국민은행", "신한은행", "하나은행", "우리은행", "카카오뱅크"]
DEPTS = ["디자인", "재무", "인사", "운영", "개발", "법무", "고객성공"]
COMPANIES = ["한빛물산", "오로라랩스", "세린테크", "파란물류", "도담스튜디오"]
PROJECTS = ["블루오션", "하모니", "프로젝트A", "새벽별"]

_RRN_W = (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)


def make_rrn(rng: random.Random) -> str:
    year = rng.randint(55, 99) if rng.random() < 0.55 else rng.randint(0, 9)
    month = rng.randint(1, 12)
    day = rng.randint(1, 28)
    gender = rng.choice([1, 2, 3, 4]) if year > 20 else rng.choice([1, 2])
    serial = "%05d" % rng.randint(0, 99999)
    body = "%02d%02d%02d%d%s" % (year, month, day, gender, serial)
    s = sum(int(body[i]) * _RRN_W[i] for i in range(12))
    chk = (11 - s % 11) % 10
    return body + str(chk)


def make_card(rng: random.Random) -> str:
    prefix = rng.choice(["4111", "4242", "5162", "3569", "6011"])
    payload = prefix + "".join(str(rng.randint(0, 9)) for _ in range(15 - len(prefix)))
    total = 0
    for i, ch in enumerate(reversed(payload)):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    chk = (10 - total % 10) % 10
    digits = payload + str(chk)
    return "%s-%s-%s-%s" % (digits[:4], digits[4:8], digits[8:12], digits[12:])


def make_phone(rng: random.Random) -> str:
    return "010-%04d-%04d" % (rng.randint(0, 9999), rng.randint(0, 9999))


def make_email(rng: random.Random) -> str:
    a = rng.choice(["minji.kim", "jun.lee", "sora.park", "haeun.choi", "daniel.reed", "yuna.seo"])
    return "%s%d@%s.co.kr" % (a, rng.randint(1, 99), rng.choice(["example", "mailbox", "workplace"]))


def make_account(rng: random.Random) -> str:
    return "%03d-%06d-%05d" % (rng.randint(100, 999), rng.randint(100000, 999999), rng.randint(10000, 99999))


def make_address_kr(rng: random.Random) -> str:
    city = rng.choice(["서울특별시", "경기도 성남시", "서울특별시"])
    d = rng.choice(DISTRICTS)
    road = rng.choice(ROADS)
    num = rng.randint(1, 300)
    dong, bld = rng.choice(ROAD_PLACE)
    return "%s %s %s %d (%s, %s) %d호" % (city, d, road, num, dong, bld, rng.randint(101, 1505))


def make_address_en(rng: random.Random) -> str:
    return "%d %s, Apt %d" % (rng.randint(10, 999), rng.choice(STREETS_EN), rng.randint(1, 90))


def make_passport(rng: random.Random) -> str:
    return "%s%d" % (rng.choice("MS"), rng.randint(10000000, 99999999))


def make_driver(rng: random.Random) -> str:
    return "%02d-%02d-%06d-%02d" % (rng.randint(11, 99), rng.randint(10, 99), rng.randint(100000, 999999), rng.randint(10, 99))


def make_secret(rng: random.Random) -> Tuple[str, str]:
    k = rng.choice(["sk", "ghp", "bearer", "hex"])
    if k == "sk":
        return "SECRET", "sk" + "-" + "".join(rng.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(28))
    if k == "ghp":
        return "SECRET", "ghp_" + "".join(rng.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(30))
    if k == "bearer":
        return "SECRET", "Bearer " + "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(28))
    return "SECRET", "".join(rng.choice("0123456789abcdef") for _ in range(40))


@dataclass
class Gold:
    kind: str
    value: str
    start: int
    end: int


@dataclass
class Doc:
    doc_id: str
    text: str
    gold: List[Gold] = field(default_factory=list)
    decoys: List[Tuple[str, str]] = field(default_factory=list)  # (label, text)


class Builder:
    """Accumulate text while recording exact gold offsets."""

    def __init__(self) -> None:
        self.parts: List[str] = []
        self.pos: int = 0
        self.gold: List[Gold] = []
        self.decoys: List[Tuple[str, str]] = []

    def add(self, s: str) -> None:
        self.parts.append(s)
        self.pos += len(s)

    def entity(self, kind: str, value: str) -> None:
        self.gold.append(Gold(kind, value, self.pos, self.pos + len(value)))
        self.add(value)

    def decoy(self, label: str, value: str) -> None:
        self.decoys.append((label, value))
        self.add(value)

    def text(self) -> str:
        return "".join(self.parts)


def _doc_hr(rng: random.Random, i: int) -> Doc:
    b = Builder()
    name = rng.choice(SURNAMES) + rng.choice(GIVEN) + rng.choice(GIVEN)
    b.add("[인사 메모 · %s팀 · 2026-%02d-%02d]\n" % (rng.choice(DEPTS), rng.randint(1, 12), rng.randint(1, 28)))
    b.add("성명: "); b.entity("NAME", name); b.add("\n")
    r = make_rrn(rng); b.add("주민등록번호: "); b.entity("RRN", r[:6] + "-" + r[6:]); b.add("\n")
    b.add("연락처: "); b.entity("PHONE", make_phone(rng)); b.add("\n")
    b.add("이메일: "); b.entity("EMAIL", make_email(rng)); b.add("\n")
    b.add("주소: "); b.entity("ADDRESS", make_address_kr(rng)); b.add("\n")
    b.add("급여 계좌: "); b.entity("ACCOUNT", make_account(rng)); b.add(" (%s)\n" % rng.choice(BANKS))
    b.add("입사일 2024-%02d-%02d, 사번 E-%04d, 연봉 48,000,000원.\n" % (rng.randint(1, 12), rng.randint(1, 28), rng.randint(1000, 9999)))
    bad = make_rrn(rng); bad = bad[:12] + str((int(bad[12]) + 1) % 10)
    b.add("(참고: 이전 명부의 ")
    b.decoy("invalid_rrn", bad[:6] + "-" + bad[6:])
    b.add("는 체크섬 오류로 무효.)\n")
    return Doc("kr-hr-%04d" % i, b.text(), b.gold, b.decoys)


def _doc_hospital(rng: random.Random, i: int) -> Doc:
    b = Builder()
    name = rng.choice(SURNAMES) + rng.choice(GIVEN) + rng.choice(GIVEN)
    b.add("외래 진료 기록\n")
    b.add("환자 "); b.entity("NAME", name); b.add(" 님 (")
    r = make_rrn(rng); b.entity("RRN", r[:6] + "-" + r[6:]); b.add(")\n")
    b.add("연락처 "); b.entity("PHONE", make_phone(rng)); b.add(" / 이메일 "); b.entity("EMAIL", make_email(rng)); b.add("\n")
    b.add("보호자 연락처: "); b.entity("PHONE", "02-%04d-%04d" % (rng.randint(200, 599), rng.randint(0, 9999))); b.add("\n")
    b.add("주소 "); b.entity("ADDRESS", make_address_kr(rng)); b.add("\n")
    b.add("여권번호 "); b.entity("PASSPORT", make_passport(rng)); b.add(", 결제카드 "); b.entity("CARD", make_card(rng)); b.add("\n")
    b.add("진료일 2026-12-25 14:30, 진료비 128,000원, 본인부담금 38,000원. 영수증번호 20261225-0001.\n")
    bad_card = make_card(rng); last = int(bad_card[-1]); bad_card = bad_card[:-1] + str((last + 1) % 10)
    b.add("메모: 카드 ")
    b.decoy("invalid_card", bad_card)
    b.add(" 는 Luhn 불일치로 거절된 번호.\n")
    return Doc("kr-hospital-%04d" % i, b.text(), b.gold, b.decoys)


def _doc_legal(rng: random.Random, i: int) -> Doc:
    b = Builder()
    a_name = rng.choice(SURNAMES) + rng.choice(GIVEN) + rng.choice(GIVEN)
    b.add("내용증명 초안 — 수신자: "); b.entity("NAME", a_name); b.add(" 님\n")
    b.add("대리인 "); b.entity("NAME", rng.choice(SURNAMES) + rng.choice(GIVEN) + rng.choice(GIVEN)); b.add(" 변호사\n")
    b.add("등기 수령지: "); b.entity("ADDRESS", make_address_kr(rng)); b.add("\n")
    b.add("연락처 "); b.entity("PHONE", make_phone(rng)); b.add(" / "); b.entity("EMAIL", make_email(rng)); b.add("\n")
    b.add("운전면허 "); b.entity("DRIVER", make_driver(rng)); b.add(", 환급 계좌 "); b.entity("ACCOUNT", make_account(rng)); b.add("\n")
    b.add("임대차 보증금 250,000,000원, 계약일 2025-03-04, 계약번호 2025-0311.\n")
    b.add("첨부: API 인증키(테스트) "); s_kind, s_val = make_secret(rng); b.entity(s_kind, s_val); b.add("\n")
    return Doc("kr-legal-%04d" % i, b.text(), b.gold, b.decoys)


def _doc_en(rng: random.Random, i: int) -> Doc:
    b = Builder()
    b.add("Incident note (%s) — 2026-%02d-%02d\n" % (rng.choice(COMPANIES), rng.randint(1, 12), rng.randint(1, 28)))
    b.add("Name: "); b.entity("NAME", rng.choice(EN_FIRST) + " " + rng.choice(EN_LAST)); b.add("\n")
    b.add("Email: "); b.entity("EMAIL", make_email(rng)); b.add("\n")
    b.add("Phone: "); b.entity("PHONE", make_phone(rng)); b.add("\n")
    b.add("Address: "); b.entity("ADDRESS", make_address_en(rng)); b.add("\n")
    b.add("Card on file: "); b.entity("CARD", make_card(rng)); b.add(", account "); b.entity("ACCOUNT", make_account(rng)); b.add("\n")
    b.add("Host "); b.entity("IP", "10.%d.%d.%d" % (rng.randint(0, 255), rng.randint(0, 255), rng.randint(1, 254)))
    b.add(" logged at 09:%02d UTC; ticket TKT-%05d; amount $1,250.00.\n" % (rng.randint(0, 59), rng.randint(1, 99999)))
    b.add("See https://status.example.com/incident/%d for the public notice.\n" % rng.randint(1, 999))
    return Doc("en-note-%04d" % i, b.text(), b.gold, b.decoys)


def _doc_code(rng: random.Random, i: int) -> Doc:
    b = Builder()
    b.add("# .env sample for %s (%s)\n" % (rng.choice(PROJECTS), rng.choice(COMPANIES)))
    b.add("CLIENT_NAME="); b.entity("CLIENT", rng.choice(COMPANIES)); b.add("\n")
    b.add("OWNER_EMAIL="); b.entity("EMAIL", make_email(rng)); b.add("\n")
    s_kind, s_val = make_secret(rng); b.add("API_KEY="); b.entity(s_kind, s_val); b.add("\n")
    b.add("OWNER_PHONE="); b.entity("PHONE", make_phone(rng)); b.add("\n")
    b.add("BUILD_ID=%s\n" % "".join(rng.choice("0123456789") for _ in range(8)))
    b.add("PROJECT="); b.entity("PROJECT", rng.choice(PROJECTS)); b.add("\n")
    b.add("# note: 2026-12-25, version 1.4.2\n")
    return Doc("kr-code-%04d" % i, b.text(), b.gold, b.decoys)


TEMPLATES = (_doc_hr, _doc_hospital, _doc_legal, _doc_en, _doc_code)


def generate(n: int = 500, seed: int = SEED) -> List[Doc]:
    """Generate ``n`` documents, cycling through the five templates."""
    rng = random.Random(seed)
    docs: List[Doc] = []
    for i in range(n):
        tpl = TEMPLATES[i % len(TEMPLATES)]
        docs.append(tpl(rng, i))
    return docs


def gold_kinds(docs: List[Doc]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for d in docs:
        for g in d.gold:
            out[g.kind] = out.get(g.kind, 0) + 1
    return out


if __name__ == "__main__":
    ds = generate(10)
    print(ds[0].text)
    print(gold_kinds(ds))
