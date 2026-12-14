"""Pilot: Wikimedia Commons'tan lisansli Turk mutfagi gorselleri toplar, temizler, ZIP'ler.

Kullanim: python scripts/pilot_image.py [hedef_adet]
Kategoriler ve anahtar kelimeler: configs/cuisine_categories.json
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evren_toolkit import credits, export, imageclean, sources
from evren_toolkit.config import settings
from evren_toolkit.db import Store

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "configs" / "cuisine_categories.json").read_text(encoding="utf-8"))
TARGET = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
PER_CLASS = max(25, TARGET // len(CFG))
DATASET_ID = "img-commons-tr-cuisine"


def log(*a):
    print(*a, flush=True)


def main() -> None:
    store = Store()
    dataset_dir = settings.dataset_dir(DATASET_ID)
    images_dir = dataset_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    store.upsert_dataset(DATASET_ID, "image", "Türk mutfağı görsel sınıflandırma",
                         source="Wikimedia Commons",
                         license="Dosya bazlı CC0/PD/CC BY/CC BY-SA (NC-ND dışlandı)",
                         meta={"categories": {k: v["cat"] for k, v in CFG.items()},
                               "per_class": PER_CLASS})

    raw_path = dataset_dir / "raw_manifest.json"
    skip_download = "--skip-download" in sys.argv or (
        raw_path.exists() and sum(1 for _ in images_dir.rglob("*.jpg")) > 50)

    if skip_download and raw_path.exists():
        manifest = json.loads(raw_path.read_text(encoding="utf-8"))
        rows = manifest.get("images", [])
        log(f"indirme atlandı: mevcut {len(rows)} görsel kaydı kullanılıyor")
    else:
        run = store.start_run(DATASET_ID, "pilot-download")
        t0 = time.time()
        rows = []
        stats: dict[str, dict] = {}
        for label, spec in CFG.items():
            try:
                cand = sources.commons_manifest(spec["cat"], depth=1, limit=PER_CLASS * 2,
                                                keywords=spec.get("kw"), label=label)
            except Exception as e:
                log(f"[{label}] manifest hata: {type(e).__name__}: {str(e)[:120]}")
                stats[label] = {"error": str(e)[:120]}
                continue
            n_conf = sum(1 for r in cand if r["license_ok"] and r["is_photo"] and r.get("label_confident", True))
            kept = sources.download_commons(cand, DATASET_ID, images_dir, store,
                                            per_class=PER_CLASS, max_px=1280)
            rows.extend(kept)
            stats[label] = {"listed": len(cand), "license_ok_confident": n_conf, "downloaded": len(kept)}
            log(f"[{label:14}] listelenen={len(cand):4d} uygun={n_conf:4d} indirilen={len(kept):4d}")
        dl_elapsed = round(time.time() - t0, 1)
        store.finish_run(run, "ok", stats)

        manifest = {
            "dataset_id": DATASET_ID,
            "title": "Türk mutfağı görsel sınıflandırma (Wikimedia Commons)",
            "description": ("Türk mutfağının birden çok yemek/içecek sınıfından, yeniden dağıtıma uygun "
                            "lisanslı fotoğraflar. Sınıf etiketi Wikimedia Commons kategori üyeliğinden "
                            "ve başlık/açıklama anahtar kelime eşleşmesinden türetilmiştir."),
            "source": "Wikimedia Commons (commons.wikimedia.org)",
            "license": "Dosya bazlı: CC0 / Public Domain / CC BY / CC BY-SA; NC ve ND dışlandı",
            "license_note": "Her dosyanın yazarı ve lisansı ATTRIBUTION.md dosyasındadır.",
            "images": rows, "kept": len(rows),
            "categories": {k: v["cat"] for k, v in CFG.items()},
            "download_stats": stats, "download_elapsed_s": dl_elapsed,
        }
        raw_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        log(f"indirme bitti: {len(rows)} görsel, {dl_elapsed}s")

    # ---- temizlik ----
    run = store.start_run(DATASET_ID, "pilot-clean")
    t1 = time.time()
    report = imageclean.scan_images(images_dir, class_names=sorted(CFG))
    infos = report.pop("images")
    by_path = {r.get("local_path"): r for r in rows if r.get("local_path")}
    src_fields = ("title", "artist", "credit", "license", "license_url", "page_url", "url", "description")
    # ONEMLI: lisans/atıf alanları kalite alanlarıyla BIRLESTIRILIR.
    # Aksi halde ATTRIBUTION.md bos kalir ve lisans uyumu bozulur.
    for info in infos:
        src = by_path.get(info["path"], {})
        for k in src_fields:
            if src.get(k):
                info[k] = src[k]
        store.upsert_asset(DATASET_ID, info["path"], sha256=info["sha256"], phash=info["phash"],
                           width=info["width"], height=info["height"], bytes=info["bytes"],
                           label=Path(info["path"]).parent.name,
                           status=info["status"], reasons=info["reasons"],
                           meta={k: src.get(k) for k in src_fields})
        if info["status"] == "review":
            store.add_review(DATASET_ID, info["path"], "image", ",".join(info["reasons"]), info)
    objs = [imageclean.ImageInfo(**{k: i[k] for k in ("path", "sha256", "phash", "width", "height",
                                                     "bytes", "blur", "status", "reasons")}) for i in infos]
    splits = imageclean.assign_splits(objs, seed=42)
    for p, s in splits.items():
        store.upsert_asset(DATASET_ID, p, split=s)
    leaks = imageclean.split_leakage(objs, splits)
    status = report["status"]
    split_c = Counter(splits.values())
    manifest.update({
        "images": infos, "quality": report, "splits": splits, "leakage": leaks,
        "split_summary": f"{split_c.get('train', 0)}/{split_c.get('val', 0)}/{split_c.get('test', 0)}",
        "kept": status.get("keep", 0),
    })
    (dataset_dir / "clean_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                                    encoding="utf-8")
    store.finish_run(run, "ok", status)
    log("temizlik:", json.dumps({"status": status, "duplicates": len(report["duplicates"]),
                                 "leakage": len(leaks), "split": dict(split_c),
                                 "balance": report["class_balance"]}, ensure_ascii=False, indent=1))
    log(f"temizlik {round(time.time() - t1, 1)}s")

    # ---- disa aktarma ----
    run = store.start_run(DATASET_ID, "pilot-export")
    est = credits.estimate(status.get("keep", 0), labelled=False, published=True).as_dict()
    zip_path = export.build_image_zip(dataset_dir, settings.exports, DATASET_ID, manifest,
                                      sorted(CFG), credit_info=est)
    store.finish_run(run, "ok", {"zip": str(zip_path)})
    log("ZIP:", zip_path, round(zip_path.stat().st_size / 1e6, 1), "MB")
    log("kredi tahmini:", est["total_cr"], "CR / tavan", est["capped_total_cr"])


if __name__ == "__main__":
    main()
