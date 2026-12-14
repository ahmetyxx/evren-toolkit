"""Pilot: mevzuat.gov.tr resmi PDF'lerinden madde korpusu + kalite + ZIP."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evren_toolkit import credits, export, sources, textclean
from evren_toolkit.config import settings
from evren_toolkit.db import Store

DATASET_ID = "text-mevzuat-tr"


def main() -> None:
    store = Store()
    dataset_dir = settings.dataset_dir(DATASET_ID)
    store.upsert_dataset(DATASET_ID, "text", "Türk mevzuatı madde korpusu",
                         source="mevzuat.gov.tr", license="Resmi metin (FSEK m.31)")
    run = store.start_run(DATASET_ID, "pilot-mevzuat")
    t0 = time.time()
    records = sources.fetch_mevzuat_laws(DATASET_ID, store)
    print(f"ham madde: {len(records)}", flush=True)
    records, dup = textclean.dedupe_texts(records)
    rep = textclean.build_text_report(records, "classification")
    out = textclean.export_text_dataset(records, "classification", dataset_dir / "text")
    manifest = {
        "dataset_id": DATASET_ID,
        "title": "Türk mevzuatı madde korpusu",
        "description": ("Türkiye Cumhuriyeti kanunlarının madde düzeyinde ayrıştırılmış resmi metinleri. "
                        "Hukuki RAG, uzun bağlam ve Türkçe sınıflandırma eğitimi için uygundur."),
        "task": "classification",
        "source": "mevzuat.gov.tr resmi PDF'ler (Mevzuat Bilgi Sistemi)",
        "license": "Resmi metin — FSEK m.31 uyarınca eser sayılmaz; atıf dosyası yine de üretildi",
        "classes": sorted({r.get("label") for r in records if r.get("label")}),
        "kept": out["kept"], "quality": rep, "items": records,
        "split_summary": "/".join(str(out["counts"][k]) for k in ("train", "validation", "test")),
        "fields": {"text": "madde metni", "label": "konu", "law_no": "kanun no",
                   "article_no": "madde no", "source": "kaynak URL"},
        "limitations": ("PDF metin çıkarımı satır sonu/başlık gürültüsü içerebilir; madde bölme regex tabanlıdır "
                        "ve tüm kanunlar için kusursuz değildir. Yapay zekâ ile üretilmiş örnek YOKTUR."),
        "split_ratios": [0.9, 0.05, 0.05],
    }
    (dataset_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    store.finish_run(run, "ok", {"kept": out["kept"], "dup": len(dup)})

    est = credits.estimate(out["kept"], labelled=True, published=True).as_dict()
    zip_path = export.build_text_zip(dataset_dir, settings.exports, DATASET_ID, manifest, credit_info=est)
    print(json.dumps({
        "records": len(records), "kept": out["kept"], "duplicates": len(dup),
        "counts": out["counts"], "labels": rep["labels"], "turkish_ratio": rep["turkish_ratio"],
        "avg_chars": rep["avg_chars"], "privacy": rep["privacy"],
        "zip": str(zip_path), "zip_mb": round(zip_path.stat().st_size / 1e6, 2),
        "elapsed_s": round(time.time() - t0, 1),
        "credit": {k: est[k] for k in ("total_cr", "capped_total_cr")},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
