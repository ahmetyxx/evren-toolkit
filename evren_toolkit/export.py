"""Disa aktarma: EVREN uyumlu ZIP'ler, README/dataset card, lisans dosyalari,
kalite raporu, kredi tahmini ve onerilen egitim parametreleri."""
from __future__ import annotations

import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import credits
from .config import EVREN_LIMITS, settings

CARD_TEMPLATE = """# {title}

{description}

## Özet
- **Modülite:** {kind_label}
- **Görev:** {task}
- **Öge sayısı:** {items}
- **Sınıflar:** {classes}
- **Dil:** {language}
- **Kümeler:** train/val/test = {split_summary}

## Kaynak ve lisans
- **Kaynak:** {source}
- **Lisans:** {license}
- **Atıf:** {attribution}
- **Toplama tarihi:** {created}
{license_note}

## Yapı
```
{structure}
```

## Kalite kontrolü
{quality}

## Sınırlamalar
{limitations}

## Kullanım
{usage}

---
Bu dosya EVREN Dataset Toolkit tarafından üretildi. Yükleme ve yayınlama kullanıcı kontrolündedir;
araç platformla otomatik etkileşim kurmaz.
"""

TRAIN_PARAMS = {
    "image_detection": {
        "architecture": "YOLOv8/v11 (nano→small pilot, large→xlarge ölçek)",
        "task": "detection",
        "imgsz": 640,
        "epochs": "100 (pilot), 150-300 (ölçekli)",
        "batch": "16 (6 GB VRAM'de -1/auto veya 8 deneyin)",
        "optimizer": "auto (SGD/AdamW)",
        "lr0": 0.01,
        "patience": 50,
        "augment": "mosaic, hsv, fliplr; dikey çevirme sınıf semantiğine göre kapalı",
        "note": "EVREN GPU tier seçimi: pilot için tek GPU tier, ölçek için 2-4 GPU.",
    },
    "image_classification": {
        "architecture": "ResNet50 / ViT-B/16",
        "task": "classification",
        "imgsz": 224,
        "epochs": "20-40 (transfer learning)",
        "batch": 32,
        "optimizer": "AdamW",
        "lr0": 3e-4,
        "note": "Sınıf dengesi için class weights veya oversampling.",
    },
    "text_classification": {
        "architecture": "BERTurk / XLM-R base",
        "task": "text-classification",
        "max_length": 512,
        "epochs": "3-5",
        "batch": 16,
        "lr": 2e-5,
        "note": "Uzun maddeler için chunking + başlık öneki.",
    },
    "text_sft": {
        "architecture": "Qwen/Gemma tabanlı SFT (LoRA)",
        "task": "causal-lm",
        "max_length": 2048,
        "epochs": "1-3",
        "batch": 4,
        "grad_accum": 8,
        "lr": 1e-4,
        "lora_r": 16,
        "note": "Yalnızca doğrulanmış, lisansı uygun kayıtlarla; sentetik veri oranı raporlanmalı.",
    },
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def write_manifest(out_dir: Path, name: str, manifest: dict) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{name}.manifest.json"
    p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def write_attribution(out_dir: Path, rows: list[dict], source: str, license_name: str) -> Path:
    lines = [
        "# Kaynak ve Lisans Bilgileri", "",
        f"- Kaynak: {source}",
        f"- Lisans: {license_name}",
        f"- Oluşturma: {_now()}",
        "- Bu dosya, eser sahiplerinin atıf koşullarını karşılamak için üretilmiştir.",
        "", "## Öğe Bazlı Atıf", "",
        "| Dosya | Başlık | Yazar | Lisans | Kaynak URL |",
        "|---|---|---|---|---|",
    ]
    for r in rows[:5000]:
        lines.append(
            "| {f} | {t} | {a} | {l} | {u} |".format(
                f=(r.get("local_path") or r.get("id") or "").split("/")[-1].split("\\")[-1],
                t=(r.get("title") or "").replace("|", "/")[:120],
                a=(r.get("artist") or r.get("author") or "").replace("|", "/")[:80],
                l=(r.get("license") or "").replace("|", "/"),
                u=(r.get("page_url") or r.get("url") or "")[:200],
            )
        )
    p = out_dir / "ATTRIBUTION.md"
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


def build_image_zip(dataset_dir: Path, out_dir: Path, name: str, manifest: dict,
                    classes: list[str], credit_info: dict | None = None) -> Path:
    """ImageFolder + YOLO iskeleti + belgeler iceren ZIP.
    EVREN: sinif klasorleri (siniflandirma) ve YOLO TXT algilanir; ZIP <= 30 GB."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    export_dir = out_dir / f"{name}-{stamp}"
    export_dir.mkdir(parents=True, exist_ok=True)

    src = dataset_dir / "images"
    kept = manifest.get("images", [])
    for row in kept:
        if row.get("status") != "keep":
            continue
        p = Path(row["path"])
        if not p.exists():
            continue
        label = row.get("label") or "unlabeled"
        dest = export_dir / "images" / label / p.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copy2(p, dest)

    # classes.txt + data.yaml (YOLO kullanimi icin iskelet; etiket yoksa bos)
    (export_dir / "classes.txt").write_text("\n".join(classes) + "\n", encoding="utf-8")
    yaml = ["path: .", "train: images", "val: images", f"nc: {len(classes)}", "names:"]
    yaml += [f"  {i}: {c}" for i, c in enumerate(classes)]
    (export_dir / "data.yaml").write_text("\n".join(yaml) + "\n", encoding="utf-8")

    card = CARD_TEMPLATE.format(
        title=manifest.get("title", name),
        description=manifest.get("description", ""),
        kind_label="Görsel (sınıflandırma)",
        task="image-classification",
        items=manifest.get("kept", len(kept)),
        classes=", ".join(classes),
        language="tr / görsel",
        split_summary=manifest.get("split_summary", "tanımsız"),
        source=manifest.get("source", ""),
        license=manifest.get("license", ""),
        attribution="ATTRIBUTION.md",
        created=_now(),
        license_note=manifest.get("license_note", ""),
        structure="images/<sinif>/<dosya>.jpg\nclasses.txt\ndata.yaml\nATTRIBUTION.md",
        quality=json.dumps(manifest.get("quality", {}), ensure_ascii=False, indent=2),
        limitations=manifest.get("limitations", "Etiketler kategori üyeliğinden türetilmiştir; örneklemeli doğrulama önerilir."),
        usage="EVREN'de yeni veri seti (Görsel) oluşturup bu ZIP'i 'İçe Aktar' ile yükleyin.",
    )
    (export_dir / "README.md").write_text(card, encoding="utf-8")
    write_attribution(export_dir, kept, manifest.get("source", ""), manifest.get("license", ""))
    (export_dir / "quality_report.json").write_text(json.dumps(manifest.get("quality", {}), ensure_ascii=False, indent=2), encoding="utf-8")
    if credit_info:
        (export_dir / "credit_estimate.json").write_text(json.dumps(credit_info, ensure_ascii=False, indent=2), encoding="utf-8")
    (export_dir / "train_params.json").write_text(
        json.dumps(TRAIN_PARAMS["image_classification"], ensure_ascii=False, indent=2), encoding="utf-8")

    zip_path = out_dir / f"{name}-{stamp}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(export_dir.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(export_dir).as_posix())
    size_gb = zip_path.stat().st_size / 1e9
    if size_gb > EVREN_LIMITS["max_zip_gb"]:
        raise ValueError(f"ZIP {size_gb:.2f} GB; EVREN siniri {EVREN_LIMITS['max_zip_gb']} GB")
    return zip_path


def build_text_zip(dataset_dir: Path, out_dir: Path, name: str, manifest: dict,
                   csv_name: str = "all.csv", credit_info: dict | None = None) -> Path:
    """JSONL/CSV/Parquet + dataset card. EVREN NLP kayit tablosuna yuklenir."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    export_dir = out_dir / f"{name}-{stamp}"
    export_dir.mkdir(parents=True, exist_ok=True)
    data_dir = dataset_dir / "text"
    for fname in ("train.jsonl", "validation.jsonl", "test.jsonl", "all.csv", "all.parquet"):
        src = data_dir / fname
        if src.exists():
            shutil.copy2(src, export_dir / fname)

    card = CARD_TEMPLATE.format(
        title=manifest.get("title", name),
        description=manifest.get("description", ""),
        kind_label="Metin (NLP)",
        task=manifest.get("task", "classification"),
        items=manifest.get("kept", 0),
        classes=", ".join(manifest.get("classes", [])),
        language="tr",
        split_summary=manifest.get("split_summary", ""),
        source=manifest.get("source", ""),
        license=manifest.get("license", ""),
        attribution="ATTRIBUTION.md",
        created=_now(),
        license_note=manifest.get("license_note", ""),
        structure="train.jsonl\nvalidation.jsonl\ntest.jsonl\nall.csv\nall.parquet",
        quality=json.dumps(manifest.get("quality", {}), ensure_ascii=False, indent=2),
        limitations=manifest.get("limitations", ""),
        usage="EVREN'de yeni veri seti (Metin/NLP, BETA) oluşturup dosyaları yükleyin; kayıt tablosu JSONL/CSV/Parquet kabul eder.",
    )
    (export_dir / "README.md").write_text(card, encoding="utf-8")
    write_attribution(export_dir, manifest.get("items", []), manifest.get("source", ""), manifest.get("license", ""))
    (export_dir / "quality_report.json").write_text(json.dumps(manifest.get("quality", {}), ensure_ascii=False, indent=2), encoding="utf-8")
    (export_dir / "schema.json").write_text(json.dumps({
        "task": manifest.get("task"),
        "fields": manifest.get("fields", {}),
        "splits": ["train", "validation", "test"],
        "split_ratios": manifest.get("split_ratios", [0.9, 0.05, 0.05]),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    if credit_info:
        (export_dir / "credit_estimate.json").write_text(json.dumps(credit_info, ensure_ascii=False, indent=2), encoding="utf-8")
    params = TRAIN_PARAMS["text_sft"] if manifest.get("task") in ("instruction", "tool_calling") \
        else TRAIN_PARAMS["text_classification"]
    (export_dir / "train_params.json").write_text(
        json.dumps(params, ensure_ascii=False, indent=2), encoding="utf-8")

    zip_path = out_dir / f"{name}-{stamp}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(export_dir.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(export_dir).as_posix())
    return zip_path


def estimate_for(unique_items: int, labelled: bool, published: bool = True) -> dict:
    return credits.estimate(unique_items, labelled=labelled, published=published).as_dict()
