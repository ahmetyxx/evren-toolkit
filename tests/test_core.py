"""Birim testleri: kredi, etiket dogrulama, duplikat, metin kalite, PII, export."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from evren_toolkit import credits, textclean
from evren_toolkit.imageclean import ImageInfo, class_balance, dedupe, parse_yolo_label, split_leakage, write_yolo_label
from evren_toolkit.privacy import redact, scan_text, summarize


# ------------------------------------------------------------- kredi

def test_credit_tiers_cumulative():
    e = credits.estimate(1000, labelled=False, published=False)
    # 100+500+1000 kademeleri birikmeli: 2+5+15
    assert e.total == 22.0


def test_credit_cap():
    e = credits.estimate(10000, labelled=True, published=True)
    assert e.total == 40 + 25 + 15 + 5 + 2 + 8 + 5
    assert e.capped_total == 100.0


def test_credit_already_claimed():
    e = credits.estimate(500, published=False,
                         already_claimed={"data-upload-100", "data-upload-500"})
    assert e.total == 0.0


def test_next_threshold():
    assert credits.next_threshold(900) == (1000, 15.0)
    assert credits.next_threshold(10000) is None


# ------------------------------------------------------------- YOLO etiket

def test_yolo_parse_clips_and_drops_zero(tmp_path: Path):
    p = tmp_path / "a.txt"
    p.write_text("0 0.5 0.5 0.2 0.2\n1 0.95 0.5 0.4 0.2\n2 0.5 0.5 0.0 0.1\nbozuk satir\n", encoding="utf-8")
    res = parse_yolo_label(p, expected_classes=3)
    # satir 2: kismen disarida -> kirpilir ve tutulur; satir 3: sifir alan -> atilir
    assert len(res["boxes"]) == 2
    assert any("kirpildi" in x for x in res["problems"])
    assert any("sifir-alan" in x for x in res["problems"])
    assert any("alan-sayisi" in x for x in res["problems"])
    for b in res["boxes"]:
        assert b["cx"] - b["w"] / 2 >= -1e-6
        assert b["cx"] + b["w"] / 2 <= 1.000001


def test_yolo_fully_outside_dropped(tmp_path: Path):
    p = tmp_path / "c.txt"
    p.write_text("1 1.2 0.5 0.4 0.2\n", encoding="utf-8")
    res = parse_yolo_label(p, expected_classes=3)
    assert res["boxes"] == []
    assert res["empty"] is True


def test_yolo_clip_keeps_partial_box(tmp_path: Path):
    p = tmp_path / "b.txt"
    p.write_text("0 0.95 0.5 0.3 0.2\n", encoding="utf-8")
    res = parse_yolo_label(p, expected_classes=1)
    assert len(res["boxes"]) == 1
    b = res["boxes"][0]
    assert abs((b["cx"] + b["w"] / 2) - 1.0) < 1e-6
    assert any("kirpildi" in x for x in res["problems"])


def test_yolo_write_roundtrip(tmp_path: Path):
    p = tmp_path / "out.txt"
    boxes = [{"class_id": 1, "cx": 0.5, "cy": 0.5, "w": 0.25, "h": 0.25}]
    write_yolo_label(p, boxes)
    again = parse_yolo_label(p, expected_classes=2)
    assert again["boxes"][0]["class_id"] == 1
    assert not again["problems"]


def test_yolo_missing_and_empty(tmp_path: Path):
    assert parse_yolo_label(tmp_path / "yok.txt")["problems"] == ["etiket-dosyasi-yok"]
    empty = tmp_path / "e.txt"
    empty.write_text("", encoding="utf-8")
    assert parse_yolo_label(empty)["empty"] is True


# ------------------------------------------------------------- duplikat

def _info(path: str, sha: str, ph: str, status: str = "keep") -> ImageInfo:
    return ImageInfo(path, sha, ph, 800, 600, 100_000, 200.0, status, [])


def test_dedupe_exact_and_near():
    a = _info("a.jpg", "s1", "f0f0f0f0f0f0f0f0")
    b = _info("b.jpg", "s1", "f0f0f0f0f0f0f0f0")
    c = _info("c.jpg", "s2", "f0f0f0f0f0f0f0f1")  # 1 bit uzak
    d = _info("d.jpg", "s3", "0000000000000000")
    infos, rep = dedupe([a, b, c, d], max_distance=6)
    assert a.status == "keep"
    assert b.status == "duplicate"
    assert c.status == "duplicate"
    assert d.status == "keep"
    assert {r["type"] for r in rep} == {"exact", "near"}


def test_split_leakage_detects_cross_split():
    a = _info("a.jpg", "s1", "f0f0f0f0f0f0f0f0")
    b = _info("b.jpg", "s2", "f0f0f0f0f0f0f0f1")
    leaks = split_leakage([a, b], {"a.jpg": "train", "b.jpg": "val"})
    assert len(leaks) == 1
    assert split_leakage([a, b], {"a.jpg": "train", "b.jpg": "train"}) == []


def test_class_balance():
    from collections import Counter
    bal = class_balance(Counter({"a": 90, "b": 10}))
    assert bal["total"] == 100
    assert "b" in bal["imbalanced"]
    assert bal["imbalance_ratio"] == 9.0


def test_class_balance_relative_threshold():
    """Cok sinifli setlerde sabit esik tum siniflari isaretlememeli."""
    from collections import Counter
    counts = Counter({f"c{i}": 100 for i in range(22)})
    bal = class_balance(counts)
    assert bal["imbalanced"] == []
    # Gorunur dengesizlik: bir sinif ortalamanin 1/3'unun altinda
    counts = Counter({**{f"c{i}": 100 for i in range(10)}, "c0": 5})
    bal2 = class_balance(counts)
    assert "c0" in bal2["imbalanced"]


# ------------------------------------------------------------- metin

def test_normalize_and_stats():
    t = textclean.normalize_text("Merhaba   dünya\r\n\r\n\r\nikinci  cümle.")
    assert t == "Merhaba dünya\n\nikinci cümle."
    st = textclean.text_stats(t)
    assert st["words"] == 4


def test_clean_legal_text_strips_digit_noise():
    from evren_toolkit.sources import clean_legal_text
    raw = "İletişimin tespiti ve kayda alınması3334353637 ile düzenlenmiştir."
    assert "3334" not in clean_legal_text(raw)
    raw2 = "Madde 5 – 5 835 865 895 915 950 985 1020 1065 1110 hükümleri uygulanır."
    out2 = clean_legal_text(raw2)
    assert "835 865" not in out2


def test_detect_format():
    assert textclean.detect_format([{"messages": [], "tools": []}]) == "tool_calling"
    assert textclean.detect_format([{"text": "x", "entities": []}]) == "ner"
    assert textclean.detect_format([{"question": "q", "answer": "a"}]) == "rag"
    assert textclean.detect_format([{"text": "x", "label": "y"}]) == "classification"
    assert textclean.detect_format([{"instruction": "i", "output": "o"}]) == "instruction"


def test_validate_ner_bad_range():
    rec = {"id": "1", "text": "kisa", "entities": [{"start": 0, "end": 99, "label": "PER"}]}
    assert "ner-gecersiz-aralik" in textclean.validate_record(rec, "ner")


def test_validate_instruction_needs_assistant():
    rec = {"id": "1", "messages": [{"role": "user", "content": "selam"}]}
    assert "asistan-yaniti-yok" in textclean.validate_record(rec, "instruction")


def test_text_dedupe_exact_and_near():
    items = [
        {"id": "a", "text": "Türkiye Cumhuriyeti Anayasası madde bir. Devlet şekli cumhuriyettir."},
        {"id": "b", "text": "Türkiye Cumhuriyeti Anayasası madde bir.  Devlet şekli cumhuriyettir."},
        {"id": "c", "text": "Türkiye Cumhuriyeti Anayasası madde bir Devlet şekli cumhuriyettir"},
        {"id": "d", "text": "Tamamen farklı bir cümle: bugün hava çok güzel ve güneşli."},
    ]
    out, rep = textclean.dedupe_texts(items, threshold=0.7)
    status = {i["id"]: i.get("status") for i in out}
    assert status["d"] is None
    assert status["a"] is None
    assert status["b"] == "duplicate"
    assert len(rep) >= 1


def test_turkish_detection():
    assert textclean.is_probably_turkish("Bu bir deneme cümlesidir ve Türkçe karakter içerir: çğıöşü")
    assert not textclean.is_probably_turkish("The quick brown fox jumps over the lazy dog repeatedly")


def test_text_report_and_export(tmp_path: Path):
    records = [
        {"id": f"r{i}", "text": f"Bu {i}. örnek metindir ve yeterince uzundur.", "label": "konu-a" if i % 2 else "konu-b",
         "source": "test", "license": "CC0"}
        for i in range(20)
    ]
    rep = textclean.build_text_report(records, "classification")
    assert rep["kept"] == 20
    out = textclean.export_text_dataset(records, "classification", tmp_path / "text")
    assert sum(out["counts"].values()) == 20
    assert (tmp_path / "text" / "train.jsonl").exists()
    first = json.loads((tmp_path / "text" / "train.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert "task" in first and "text" in first


# ------------------------------------------------------------- PII

def test_pii_tckn_checksum():
    # Gecerli TCKN ornegi (algoritmik olarak uretilmis)
    valid = "10000000146"
    invalid = "10000000147"
    kinds = {f.kind for f in scan_text(valid)}
    assert "tckn" in kinds
    assert not any(f.kind == "tckn" and f.value == invalid for f in scan_text(invalid))


def test_pii_redact_and_summary():
    text = "İletişim: ali@ornek.com, tel 0532 123 45 67"
    out, findings = redact(text)
    assert "[EMAIL]" in out and "[PHONE]" in out
    s = summarize(findings)
    assert s["level"] == "medium"
    assert s["counts"]["email"] == 1


def test_pii_iban_high():
    text = "IBAN: TR33 0006 1005 1978 6457 8413 26"
    s = summarize(scan_text(text))
    assert s["level"] == "high"


def test_pii_ignores_pdf_digit_columns():
    # Resmi metinlerde dipnot sutunu "3334353637" gibi bitisik rakam dizisi olarak cikar.
    text = "İletişimin tespiti ve kayda alınması3334353637 ile düzenlenmiştir."
    assert scan_text(text) == []
    # Art arda kisa sayilar da telefon/kart sayilmamali
    text2 = "5 835 865 895 915 950 985 1020 1065 1110"
    assert [f for f in scan_text(text2) if f.kind in ("phone", "card")] == []


def test_pii_card_requires_luhn():
    assert any(f.kind == "card" for f in scan_text("Kart: 4111 1111 1111 1111"))
    assert not any(f.kind == "card" for f in scan_text("Sayı: 1234 5678 9012 3456"))


# ------------------------------------------------------------- export

def test_export_text_zip(tmp_path: Path):
    from evren_toolkit import export
    data_dir = tmp_path / "text"
    records = [{"id": "a", "text": "Bir metin.", "label": "x", "source": "t", "license": "CC0", "status": None}]
    textclean.export_text_dataset(records, "classification", data_dir)
    manifest = {"title": "Test", "task": "classification", "kept": 1, "source": "t",
                "license": "CC0", "quality": {}, "items": records, "classes": ["x"],
                "split_summary": "1/0/0"}
    z = export.build_text_zip(tmp_path / "ds", tmp_path / "out", "test-ds", manifest,
                             credit_info=credits.estimate(1, labelled=True).as_dict())
    with zipfile.ZipFile(z) as zf:
        names = zf.namelist()
    assert "README.md" in names
    assert "credit_estimate.json" in names
    assert "ATTRIBUTION.md" in names
