"""Kisisel veri (PII) ve hassas icerik on kontrolleri.

Amac: yukleme oncesi riskli ornekleri isaretlemek. Regex + dogrulama tabanlidir;
kesin degildir, bu yuzden bulgular "inceleme kuyrugu"na duser, otomatik silme yapilmaz.

Onemli: resmi/hukuki metinlerde dipnot sutunlari PDF'ten "3334353637" gibi bitisik
rakam dizileri olarak cikar. Bunlar telefon/kart sanilmamali. Bu yuzden:
  * bir eslesmenin hemen onunde/arkasinda rakam varsa reddedilir,
  * kart numarasi Luhn saglamasi ister,
  * telefon en az bir ayirici karakter ister.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

TCKN_RE = re.compile(r"\b[1-9]\d{10}\b")
IBAN_RE = re.compile(r"\bTR\d{2}(?:[ ]?\d{4}){5}[ ]?\d{2}\b", re.IGNORECASE)
PHONE_RE = re.compile(
    r"(?<![\d])(?:(?:\+90|0)[\s.-]?)?(?:\(?\d{3}\)?[\s.-])\d{3}[\s.-]\d{2}[\s.-]\d{2}(?![\d])"
)
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]{2,}\b")
URL_RE = re.compile(r"https?://\S+")
PLATE_RE = re.compile(r"\b(?:0[1-9]|[1-7]\d|8[01])\s?[A-ZÇĞİÖŞÜ]{1,3}\s?\d{2,5}\b")
IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
CARD_RE = re.compile(r"(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])")

SENSITIVE_TERMS = [
    "tc kimlik", "tckn", "kimlik numarası", "adres", "telefon", "iban", "hesap numarası",
    "şifre", "parola", "gizli", "gizlidir", "hizmete özel", "özel hayatın gizliliği",
]


@dataclass
class Finding:
    kind: str
    value: str
    start: int
    end: int

    def masked(self) -> str:
        v = self.value
        if len(v) <= 4:
            return "*" * len(v)
        return v[:2] + "*" * (len(v) - 4) + v[-2:]


def _tckn_checksum_ok(value: str) -> bool:
    if len(value) != 11 or value[0] == "0":
        return False
    d = [int(c) for c in value]
    odd = sum(d[0:9:2])
    even = sum(d[1:9:2])
    if (odd * 7 - even) % 10 != d[9]:
        return False
    return sum(d[:10]) % 10 == d[10]


def _luhn_ok(digits: str) -> bool:
    total = 0
    parity = len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _embedded_in_digits(text: str, start: int, end: int) -> bool:
    before = text[start - 1] if start > 0 else ""
    after = text[end] if end < len(text) else ""
    return before.isdigit() or after.isdigit()


def _card_grouping_plausible(value: str) -> bool:
    """Kart numaralari duzenli gruplanir: 4-4-4-4, 4-6-5 (Amex) veya bitisik.

    PDF dipnot sutunlarindan gelen "5 835 865 895 915 950 985" gibi degisken
    uzunluklu sayi dizileri kart sayilmamali.
    """
    parts = re.split(r"[ -]", value.strip())
    if len(parts) == 1:
        return True
    sizes = [len(p) for p in parts]
    if len(sizes) == 4 and len(set(sizes)) == 1:
        return True
    if sizes in ([4, 6, 5], [4, 6, 4], [4, 4, 4, 3]):
        return True
    return False


def scan_text(text: str, check_tckn: bool = True) -> list[Finding]:
    findings: list[Finding] = []
    for m in TCKN_RE.finditer(text):
        if _embedded_in_digits(text, m.start(), m.end()):
            continue
        if not check_tckn or _tckn_checksum_ok(m.group()):
            findings.append(Finding("tckn", m.group(), m.start(), m.end()))
    for m in IBAN_RE.finditer(text):
        findings.append(Finding("iban", m.group(), m.start(), m.end()))
    for m in EMAIL_RE.finditer(text):
        findings.append(Finding("email", m.group(), m.start(), m.end()))
    for m in PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if len(digits) < 10 or _embedded_in_digits(text, m.start(), m.end()):
            continue
        findings.append(Finding("phone", m.group(), m.start(), m.end()))
    for m in IP_RE.finditer(text):
        findings.append(Finding("ip", m.group(), m.start(), m.end()))
    for m in CARD_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if len(digits) not in (13, 14, 15, 16, 17, 18, 19):
            continue
        if not _card_grouping_plausible(m.group()):
            continue
        if _embedded_in_digits(text, m.start(), m.end()) or not _luhn_ok(digits):
            continue
        findings.append(Finding("card", m.group(), m.start(), m.end()))
    for m in PLATE_RE.finditer(text):
        if _embedded_in_digits(text, m.start(), m.end()):
            continue
        findings.append(Finding("plate", m.group(), m.start(), m.end()))
    findings.sort(key=lambda f: f.start)
    return findings


def risk_level(findings: list[Finding]) -> str:
    kinds = {f.kind for f in findings}
    if kinds & {"tckn", "iban", "card"}:
        return "high"
    if kinds & {"phone", "email", "plate"}:
        return "medium"
    if findings:
        return "low"
    return "none"


def redact(text: str) -> tuple[str, list[Finding]]:
    findings = scan_text(text)
    # sondan basa dogru degistir ki indeksler kaymasin
    out = text
    for f in sorted(findings, key=lambda x: x.start, reverse=True):
        out = out[:f.start] + f"[{f.kind.upper()}]" + out[f.end:]
    return out, findings


def summarize(findings: list[Finding]) -> dict:
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.kind] = counts.get(f.kind, 0) + 1
    return {"level": risk_level(findings), "counts": counts, "samples": [f.masked() for f in findings[:5]]}
