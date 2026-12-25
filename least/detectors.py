# -*- coding: utf-8 -*-
"""Deterministic, dependency-free detectors for Korean + English personal data and secrets.

Every detector is a pure function over text. Nothing here calls a model or the network:
the whole point of LEAST is that identification happens *before* anything leaves the machine.

Coverage is deliberately conservative: a rule fires on a pattern *plus* a validator
(checksum, Luhn, date sanity, surname list, role context).  Anything a rule cannot confirm
stays in the text and is therefore visible to the model -- that is the honest trade-off
documented in the report and in the browser demo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------- #
# Span
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Span:
    """One detected sensitive span in the ORIGINAL text (offsets are original)."""

    start: int
    end: int
    kind: str
    value: str
    rule: str


# --------------------------------------------------------------------------- #
# Validators
# --------------------------------------------------------------------------- #


def _rrn_check(digits13: str) -> Tuple[bool, str]:
    """Korean resident / foreigner registration number check.

    Returns (valid, variant) where variant is "rrn" (resident) or "foreign".
    """
    if len(digits13) != 13 or not digits13.isdigit():
        return False, ""
    mm = int(digits13[2:4])
    dd = int(digits13[4:6])
    if not (1 <= mm <= 12 and 1 <= dd <= 31):
        return False, ""
    gender = digits13[6]
    if gender not in "1234567890":
        return False, ""
    weights = (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)
    total = sum(int(digits13[i]) * weights[i] for i in range(12))
    base = (11 - total % 11) % 10
    check = int(digits13[12])
    if base == check:
        return True, "rrn"
    if (base + 2) % 10 == check and gender in "5678":
        return True, "foreign"
    return False, ""


def luhn_valid(digits: str) -> bool:
    if len(digits) < 13 or len(digits) > 19 or not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def luhn_check_digit(payload: str) -> str:
    """Return the Luhn check digit to append to ``payload`` (digits only)."""
    total = 0
    for i, ch in enumerate(reversed(payload)):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return str((10 - total % 10) % 10)


# --------------------------------------------------------------------------- #
# Patterns
# --------------------------------------------------------------------------- #

_RRN_RE = re.compile(r"(?<![\d])(\d{6})[- ]?(\d{7})(?![\d])")

_CARD_RE = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")
_PHONE_RE = re.compile(
    r"(?<![\d+])(?:(?:\+?82[- .]?(?:10|1[1-9]))|(?:0?1[016789]))[- .]?\d{3,4}[- .]?\d{4}(?!\d)"
)
_LANDLINE_RE = re.compile(r"(?<![\d])0[2-6][0-5]?[- .]\d{3,4}[- .]\d{4}(?!\d)")
_EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w-])")
_ACCOUNT_RE = re.compile(r"(?<![\d-])\d{2,6}-\d{2,6}-\d{2,8}(?![\d-])")
_PASSPORT_RE = re.compile(r"(?<![A-Za-z0-9])(?:[MmSs]\d{8})(?![A-Za-z0-9])")
_DRIVER_RE = re.compile(r"(?<!\d)\d{2}-\d{2}-\d{6}-\d{2}(?!\d)")
_IPV4_RE = re.compile(
    r"(?<!\d)(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?!\d)"
)
_APIKEY_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}"
    r"|AIza[0-9A-Za-z_-]{35})"
)
_BEARER_RE = re.compile(r"Bearer\s+[A-Za-z0-9._~+/-]{16,}=*")
_HEXKEY_RE = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{32,64}(?![0-9a-fA-F])")

_CITY = (
    r"(?:서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주)"
    r"(?:특별시|광역시|특별자치시|특별자치도|도)?"
)
_ADDRESS_KR_RE = re.compile(
    _CITY
    + r"\s*"
    r"(?:[가-힣]{1,6}(?:시|군|구)\s*){0,2}"
    r"[가-힣A-Za-z0-9]+(?:로|길)\s*\d+(?:-\d+)?"
    r"(?:\s*[가-힣]?길\s*\d+(?:-\d+)?)?"
    r"(?:\s*\([^)\n]{1,30}\))?"
    r"(?:\s*\d{1,5}호)?"
)
_ADDRESS_EN_RE = re.compile(
    r"(?<![\w])\d{1,5}\s+[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)*\s"
    r"(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Lane|Ln|Dr|Drive|Way|Ct|Court)\b\.?"
    r"(?:\s*,?\s*(?:Apt|Suite|Ste|Unit)\s*\.?\s*[A-Za-z0-9-]+)?"
)

# Common Korean surname initial syllables.  Used only to gate the name rules -- never alone.
_SURNAMES = set(
    "김 이 박 최 정 강 조 윤 장 임 한 오 서 신 권 황 안 송 유 류 홍 전 고 문 양 손 배 백 허 남 심 노 하 곽 성 차 주 우 구 민 진 지 엄 채 원 천 방 공 현 함 변 염 여 추 도 소 석 선 설 마 길 연 위 표 명 기 반 왕 금 옥 육 인 맹 제 모 탁 국 어 은 편 용 예 경 봉 사 부 가 복 태 피 호 두".split()
)
_SURNAME_ONE_CHAR = _SURNAMES

_NAME_ROLE_RE = re.compile(
    r"(?<![가-힣])([가-힣]{2,4})(?=[ \t]?(?:님|씨|과장|차장|부장|대리|팀장|실장|본부장|이사|박사|변호사|의사|환자|담당자|직원|증인|신청인|보호자|교사))"
)
_NAME_LABEL_RE = re.compile(
    r"(?:성명|이름|환자|신청인|담당자|계약자|예금주|수신자|발신자|대상자|고객명)\s*(?:[:：]|은|는)\s*([가-힣]{2,4})(?![가-힣])"
)
_NAME_TITLE_EN_RE = re.compile(
    r"(?<![A-Za-z])(?:Mr|Mrs|Ms|Dr|Prof)\.?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)"
)
_NAME_LABEL_EN_RE = re.compile(
    r"(?:Name|Patient|Client|Employee|Applicant|Customer|Account\s*holder)\s*:\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)"
)

# Tokens that look like a name after a role suffix but are not names.
_NAME_STOP = {
    "고객", "선생", "사장", "회장", "대표", "부장", "과장", "차장", "대리", "팀장", "실장",
    "원장", "병원", "은행", "학교", "회사", "기관", "센터", "본부", "사무", "공무",
    "담당", "관계", "현장", "지점", "지사", "본사", "계약", "신청", "보호", "관리",
}


# --------------------------------------------------------------------------- #
# Detection
# --------------------------------------------------------------------------- #


def _overlaps(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def detect_all(text: str, lexicon: Optional[Sequence[Tuple[str, str]]] = None) -> List[Span]:
    """Run every rule and return a non-overlapping list of validated spans.

    ``lexicon`` is an optional sequence of (kind, term) pairs, e.g.
    ``[("CLIENT", "한빛물산"), ("PROJECT", "오로라")]``.  Lexicon hits are
    case-insensitive for ASCII terms and exact for Hangul terms.
    """
    cands: List[Tuple[int, int, int, Span]] = []  # (priority, start, end, span)

    def add(start: int, end: int, kind: str, rule: str, prio: int = 50) -> None:
        cands.append((prio, start, end, Span(start, end, kind, text[start:end], rule)))

    # 1. RRN (validated) ------------------------------------------------------
    for m in _RRN_RE.finditer(text):
        digits = m.group(1) + m.group(2)
        ok, _variant = _rrn_check(digits)
        if ok:
            add(m.start(), m.end(), "RRN", "rrn_checksum", 90)

    # 2. Card numbers (Luhn) --------------------------------------------------
    for m in _CARD_RE.finditer(text):
        raw = m.group(0)
        compact = raw.replace(" ", "")
        digits = re.sub(r"\D", "", raw)
        if not (13 <= len(digits) <= 19) or not luhn_valid(digits):
            continue
        # A 6-7 split is a resident-number shape, and a hyphenated 3-group string is an
        # account shape -- do not reclassify those coincidental Luhn passes as cards.
        if re.fullmatch(r"\d{6}-?\d{7}", compact):
            continue
        if _ACCOUNT_RE.fullmatch(compact) and len(digits) != 16:
            continue
        add(m.start(), m.end(), "CARD", "card_luhn", 80)

    # 3. Phones ---------------------------------------------------------------
    for m in _PHONE_RE.finditer(text):
        add(m.start(), m.end(), "PHONE", "phone_kr_mobile", 70)
    for m in _LANDLINE_RE.finditer(text):
        add(m.start(), m.end(), "PHONE", "phone_kr_landline", 69)

    # 4. Email ----------------------------------------------------------------
    for m in _EMAIL_RE.finditer(text):
        add(m.start(), m.end(), "EMAIL", "email", 75)

    # 5. Bank accounts (hyphenated, 3 groups) ----------------------------------
    for m in _ACCOUNT_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 9 <= len(digits) <= 16:
            add(m.start(), m.end(), "ACCOUNT", "account_kr_hyphen", 60)

    # 6. Passport / driver licence --------------------------------------------
    for m in _PASSPORT_RE.finditer(text):
        add(m.start(), m.end(), "PASSPORT", "passport_kr", 65)
    for m in _DRIVER_RE.finditer(text):
        add(m.start(), m.end(), "DRIVER", "driver_kr", 66)

    # 7. Addresses -------------------------------------------------------------
    for m in _ADDRESS_KR_RE.finditer(text):
        add(m.start(), m.end(), "ADDRESS", "address_kr_road", 55)
    for m in _ADDRESS_EN_RE.finditer(text):
        add(m.start(), m.end(), "ADDRESS", "address_en_street", 54)

    # 8. Names ------------------------------------------------------------------
    for m in _NAME_ROLE_RE.finditer(text):
        name = m.group(1)
        if name in _NAME_STOP:
            continue
        if name[0] in _SURNAME_ONE_CHAR and name not in _NAME_STOP:
            add(m.start(1), m.end(1), "NAME", "name_kr_role_suffix", 45)
    for m in _NAME_LABEL_RE.finditer(text):
        name = m.group(1)
        if name not in _NAME_STOP and name[0] in _SURNAME_ONE_CHAR:
            add(m.start(1), m.end(1), "NAME", "name_kr_label", 46)
    for m in _NAME_TITLE_EN_RE.finditer(text):
        add(m.start(1), m.end(1), "NAME", "name_en_title", 45)
    for m in _NAME_LABEL_EN_RE.finditer(text):
        add(m.start(1), m.end(1), "NAME", "name_en_label", 46)

    # 9. IPv4 -------------------------------------------------------------------
    for m in _IPV4_RE.finditer(text):
        add(m.start(), m.end(), "IP", "ipv4", 40)

    # 10. API keys, bearer tokens, long hex secrets -----------------------------
    for m in _APIKEY_RE.finditer(text):
        add(m.start(), m.end(), "SECRET", "api_key_prefix", 95)
    for m in _BEARER_RE.finditer(text):
        add(m.start(), m.end(), "SECRET", "bearer_token", 94)
    for m in _HEXKEY_RE.finditer(text):
        add(m.start(), m.end(), "SECRET", "hex_secret", 35)

    # 11. Custom lexicon ---------------------------------------------------------
    if lexicon:
        for label, term in lexicon:
            if not term:
                continue
            flags = 0 if any("\uac00" <= ch <= "\ud7a3" for ch in term) else re.IGNORECASE
            for m in re.finditer(re.escape(term), text, flags):
                kind = re.sub(r"[^A-Za-z0-9_]", "_", label.upper()) or "CUSTOM"
                add(m.start(), m.end(), kind, "lexicon", 85)

    # Resolve overlaps: higher priority first, then longer span, then earlier.
    cands.sort(key=lambda c: (-c[0], -(c[2] - c[1]), c[1]))
    chosen: List[Span] = []
    taken: List[Tuple[int, int]] = []
    for _p, s, e, span in cands:
        if any(_overlaps((s, e), t) for t in taken):
            continue
        chosen.append(span)
        taken.append((s, e))
    chosen.sort(key=lambda sp: sp.start)
    return chosen


KIND_ORDER = (
    "SECRET", "RRN", "CARD", "PASSPORT", "DRIVER", "PHONE", "EMAIL", "ACCOUNT",
    "ADDRESS", "NAME", "IP",
)
