"""Komut satiri arayuzu.

Ornekler:
  evren candidates
  evren commons-plan --category "Category:Baklava" --per-class 60
  evren build-image --pilot 1000
  evren mevzuat --limit 6000
  evren text-report --path D:\\EVREN-Data\\work\\...\\text\\all.csv --task classification
  evren estimate --items 1000 --labelled
  evren doctor
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import credits, export, imageclean, sources, textclean
from .config import settings
from .db import Store


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_doctor(args) -> None:
    from .nvidia import Client
    store = Store()
    out = {
        "python": sys.version.split()[0],
        "data_root": str(settings.data_root),
        "disk_free_gb": {"data_root": settings.disk_free_gb(settings.data_root),
                         "C": settings.disk_free_gb("C:/"), "D": settings.disk_free_gb("D:/") if Path("D:/").exists() else None},
        "evren_limits": {"max_file_mb": settings.max_file_mb, "max_zip_gb": settings.max_zip_gb},
        "nvidia_key": bool(settings.nvidia_api_key),
        "evren_api_key_present": bool(settings.evren_api_key),
        "pytest": True,
    }
    client = Client(store)
    if client.available:
        try:
            out["nvidia_models"] = client.verify_models()
        except Exception as e:
            out["nvidia_models_error"] = str(e)
    else:
        out["nvidia_models"] = "NVIDIA_API_KEY yok; dogrulama atlandi (model kimlikleri /models ucuyla canli dogrulandi)"
    out["api_stats_24h"] = store.api_stats(24)
    _print(out)


def cmd_candidates(args) -> None:
    _print({"weights": sources.WEIGHTS, "criteria": sources.SCORING_CRITERIA,
            "candidates": sources.ranked_candidates(args.kind)})


def cmd_commons_plan(args) -> None:
    t0 = time.time()
    rows = sources.commons_manifest(args.category, depth=args.depth, limit=args.limit)
    allowed = [r for r in rows if r["license_ok"] and r["is_photo"]]
    _print({
        "category": args.category,
        "total_listed": len(rows),
        "license_ok_photos": len(allowed),
        "licenses": _counter(r["license"] for r in rows),
        "sample": [{k: r[k] for k in ("title", "license", "width", "height", "url")} for r in allowed[:5]],
        "elapsed_s": round(time.time() - t0, 1),
    })


def _counter(values) -> dict:
    from collections import Counter
    return dict(Counter(values).most_common(15))


def cmd_build_image(args) -> None:
    """Pilot: Wikimedia Commons kategorilerinden lisansli gorseller toplayip temizler."""
    store = Store()
    dataset_id = args.id or f"img-commons-{int(time.time())}"
    cat_map = json.loads(args.categories) if args.categories else DEFAULT_CUISINE_CATEGORIES
    per_class = args.per_class
    if args.pilot:
        # 1000 hedefi: sinif sayisina gore esit dagitim
        per_class = max(20, round(args.pilot / max(len(cat_map), 1)))
    dataset_dir = settings.dataset_dir(dataset_id)
    images_dir = dataset_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    store.upsert_dataset(dataset_id, "image", args.title or "Turk mutfagi siniflandirma",
                         source="Wikimedia Commons", license="Dosya bazli CC/PD (NC-ND dislandi)",
                         meta={"categories": cat_map, "per_class": per_class})
    run = store.start_run(dataset_id, "build-image")
    started = time.time()
    all_rows: list[dict] = []
    for label, category in cat_map.items():
        rows = sources.commons_manifest(category, depth=args.depth, limit=per_class * 3)
        kept = sources.download_commons(rows, dataset_id, images_dir, store,
                                        per_class=per_class, max_px=args.max_px)
        all_rows.extend(kept)
        print(f"[{label}] aday={len(rows)} indirilen={len(kept)}", file=sys.stderr)
    manifest = {
        "dataset_id": dataset_id, "title": args.title, "source": "Wikimedia Commons",
        "license": "Dosya bazli CC0/PD/CC BY/CC BY-SA; NC ve ND dislandi",
        "license_note": "Her dosyanin lisansi ATTRIBUTION.md'de listelenmistir.",
        "images": all_rows, "kept": len(all_rows),
        "categories": cat_map,
    }
    (dataset_dir / "raw_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    store.finish_run(run, "ok", {"downloaded": len(all_rows)})
    _print({"dataset_id": dataset_id, "downloaded": len(all_rows), "dir": str(dataset_dir),
            "elapsed_s": round(time.time() - started, 1),
            "next": f"evren clean-image --dataset {dataset_id}"})


def cmd_clean_image(args) -> None:
    store = Store()
    dataset_id = args.dataset
    dataset_dir = settings.dataset_dir(dataset_id)
    ds = store.get_dataset(dataset_id)
    if not ds:
        raise SystemExit(f"Veri seti bulunamadi: {dataset_id}")
    raw = json.loads((dataset_dir / "raw_manifest.json").read_text(encoding="utf-8"))
    images_dir = dataset_dir / "images"
    run = store.start_run(dataset_id, "clean-image")
    t0 = time.time()
    class_names = sorted(raw.get("categories", {}).keys())
    if not class_names:
        class_names = sorted({p.parent.name for p in images_dir.rglob("*") if p.is_file()})
    report = imageclean.scan_images(images_dir, labels_dir=None, class_names=class_names)
    infos = report.pop("images")
    # DB'ye yaz
    path_to_row = {r["path"]: r for r in raw.get("images", [])}
    for info in infos:
        label = Path(info["path"]).parent.name
        src = path_to_row.get(info["path"], {})
        store.upsert_asset(dataset_id, info["path"], sha256=info["sha256"], phash=info["phash"],
                           width=info["width"], height=info["height"], bytes=info["bytes"],
                           label=label, status=info["status"], reasons=info["reasons"],
                           meta={k: src.get(k) for k in ("title", "artist", "license", "page_url", "url")})
        if info["status"] == "review":
            store.add_review(dataset_id, info["path"], "image", ",".join(info["reasons"]) or "inceleme", info)
    # kume atamasi (kopyalar ayni kumede kalir)
    from .imageclean import ImageInfo
    objs = [ImageInfo(**{k: i[k] for k in ("path", "sha256", "phash", "width", "height", "bytes", "blur", "status", "reasons")})
            for i in infos]
    splits = imageclean.assign_splits(objs, seed=args.seed)
    for path, split in splits.items():
        store.upsert_asset(dataset_id, path, split=split)
    leaks = imageclean.split_leakage(objs, splits)
    raw.update({"images": infos, "quality": report, "splits": splits, "leakage": leaks,
                "split_summary": _split_summary(splits), "kept": report["status"].get("keep", 0)})
    (dataset_dir / "clean_manifest.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    store.finish_run(run, "ok", report["status"])
    _print({"dataset_id": dataset_id, "status": report["status"], "duplicates": len(report["duplicates"]),
            "class_balance": report["class_balance"], "leakage": len(leaks),
            "elapsed_s": round(time.time() - t0, 1),
            "next": f"evren export-image --dataset {dataset_id}"})


def _split_summary(splits: dict[str, str]) -> str:
    from collections import Counter
    c = Counter(splits.values())
    return "/".join(str(c.get(k, 0)) for k in ("train", "val", "test"))


def cmd_export_image(args) -> None:
    store = Store()
    dataset_id = args.dataset
    dataset_dir = settings.dataset_dir(dataset_id)
    clean = dataset_dir / "clean_manifest.json"
    if not clean.exists():
        raise SystemExit("Once 'clean-image' calistirin")
    manifest = json.loads(clean.read_text(encoding="utf-8"))
    classes = sorted(manifest.get("categories", {}).keys())
    kept = manifest["status"].get("keep", 0)
    est = credits.estimate(kept, labelled=False, published=True).as_dict()
    zip_path = export.build_image_zip(dataset_dir, settings.exports, dataset_id, manifest,
                                      classes, credit_info=est)
    _print({"zip": str(zip_path), "size_mb": round(zip_path.stat().st_size / 1e6, 1),
            "unique_kept": kept, "credit_estimate": est})


DEFAULT_CUISINE_CATEGORIES = {
    "baklava": "Category:Baklava",
    "borek": "Category:Börek",
    "dolma": "Category:Dolma",
    "sarma": "Category:Sarma",
    "doner": "Category:Döner kebab",
    "turk-kahvesi": "Category:Turkish coffee",
    "meze": "Category:Meze",
    "simit": "Category:Simit",
    "pide": "Category:Pide",
    "lahmacun": "Category:Lahmacun",
    "manti": "Category:Manti",
    "tatli": "Category:Turkish delight",
}


def cmd_mevzuat(args) -> None:
    store = Store()
    dataset_id = args.id or "text-mevzuat-tr"
    dataset_dir = settings.dataset_dir(dataset_id)
    store.upsert_dataset(dataset_id, "text", "Türk mevzuatı madde korpusu",
                         source="mevzuat.gov.tr", license="Resmi metin (FSEK m.31)")
    run = store.start_run(dataset_id, "mevzuat")
    t0 = time.time()
    records = sources.fetch_mevzuat_laws(dataset_id, store)
    if args.limit:
        records = records[: args.limit]
    records, dup = textclean.dedupe_texts(records)
    for r in records:
        r.setdefault("license", "Resmi metin (FSEK m.31)")
    rep = textclean.build_text_report(records, "classification")
    out = textclean.export_text_dataset(records, "classification", dataset_dir / "text")
    manifest = {
        "dataset_id": dataset_id, "title": "Türk mevzuatı madde korpusu",
        "description": "Türkiye Cumhuriyeti kanunlarının madde düzeyinde ayrıştırılmış resmi metinleri.",
        "task": "classification", "source": "mevzuat.gov.tr resmi PDF'ler",
        "license": "Resmi metin (FSEK m.31) - eser sayılmaz; atıf dosyası yine de üretildi",
        "classes": sorted({r.get("label") for r in records if r.get("label")}),
        "kept": out["kept"], "quality": rep, "items": records,
        "split_summary": "/".join(str(out["counts"][k]) for k in ("train", "validation", "test")),
        "fields": {"text": "madde metni", "label": "konu", "law_no": "kanun no", "article_no": "madde no"},
        "limitations": "PDF metin çıkarımı satır sonu/başlık gürültüsü içerebilir; madde bölme regex tabanlıdır.",
    }
    (dataset_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    store.finish_run(run, "ok", {"kept": out["kept"], "duplicates": len(dup)})
    _print({"dataset_id": dataset_id, "records": len(records), "kept": out["kept"],
            "duplicates": len(dup), "counts": out["counts"], "quality": {k: rep[k] for k in ("turkish_ratio", "avg_chars", "privacy")},
            "elapsed_s": round(time.time() - t0, 1), "next": f"evren export-text --dataset {dataset_id}"})


def cmd_export_text(args) -> None:
    store = Store()
    dataset_id = args.dataset
    dataset_dir = settings.dataset_dir(dataset_id)
    manifest_path = dataset_dir / "manifest.json"
    if not manifest_path.exists():
        raise SystemExit("Manifest bulunamadi; once veri setini olusturun")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    kept = manifest.get("kept", 0)
    est = credits.estimate(kept, labelled=True, published=True).as_dict()
    zip_path = export.build_text_zip(dataset_dir, settings.exports, dataset_id, manifest, credit_info=est)
    _print({"zip": str(zip_path), "size_mb": round(zip_path.stat().st_size / 1e6, 1),
            "kept": kept, "credit_estimate": est})


def cmd_text_report(args) -> None:
    path = Path(args.path)
    loaded = textclean.load_text_records(path, task=args.task)
    records = loaded["records"]
    records, dup = textclean.dedupe_texts(records, text_key="text" if loaded["detected_task"] in ("classification", "pretrain", "ner") else "text")
    rep = textclean.build_text_report(records, loaded["detected_task"] or "classification")
    _print({"path": str(path), "format": loaded["format"], "detected_task": loaded["detected_task"],
            "duplicates": len(dup), "report": rep})


def cmd_estimate(args) -> None:
    _print(credits.estimate(args.items, labelled=args.labelled, published=not args.no_publish).as_dict())


def cmd_evren_check(args) -> None:
    """EVREN kataloğunda benzer veri seti var mı? (isteğe bağlı, salt-okunur).

    Yalnızca açıkça çağrıldığında ve EVREN_API_KEY varsa çalışır. Hiçbir yazma işlemi yapmaz.
    """
    from .evren_api import EvrenClient
    client = EvrenClient()
    if not client.available:
        raise SystemExit("EVREN_API_KEY tanimli degil. Salt-okunur kontrol icin anahtar gerekir.")
    _print(client.check_uniqueness(args.query, limit=args.limit))


def cmd_hf_search(args) -> None:
    _print(sources.hf_search(args.query, limit=args.limit))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="evren", description="EVREN Dataset Toolkit")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="Ortam, disk, API ve model durumu").set_defaults(fn=cmd_doctor)
    c = sub.add_parser("candidates", help="Veri seti adaylari ve puanlama")
    c.add_argument("--kind", choices=["image", "text"])
    c.set_defaults(fn=cmd_candidates)

    c = sub.add_parser("commons-plan", help="Commons kategorisinden lisansli gorsel listesi")
    c.add_argument("--category", required=True)
    c.add_argument("--depth", type=int, default=1)
    c.add_argument("--limit", type=int, default=400)
    c.set_defaults(fn=cmd_commons_plan)

    c = sub.add_parser("build-image", help="Commons'tan gorsel indir (pilot)")
    c.add_argument("--pilot", type=int, help="Hedef gorsel sayisi (or. 1000)")
    c.add_argument("--per-class", type=int, default=60)
    c.add_argument("--depth", type=int, default=1)
    c.add_argument("--max-px", type=int, default=1280)
    c.add_argument("--categories", type=str, help="JSON: {etiket: Category:Ad}")
    c.add_argument("--title", type=str)
    c.add_argument("--id", type=str)
    c.set_defaults(fn=cmd_build_image)

    c = sub.add_parser("clean-image", help="Gorsel temizlik, kopya, kalite, kumeler")
    c.add_argument("--dataset", required=True)
    c.add_argument("--seed", type=int, default=42)
    c.set_defaults(fn=cmd_clean_image)

    c = sub.add_parser("export-image", help="EVREN uyumlu ZIP olustur")
    c.add_argument("--dataset", required=True)
    c.set_defaults(fn=cmd_export_image)

    c = sub.add_parser("mevzuat", help="Mevzuat madde korpusu olustur")
    c.add_argument("--limit", type=int)
    c.add_argument("--id", type=str)
    c.set_defaults(fn=cmd_mevzuat)

    c = sub.add_parser("export-text", help="Metin ZIP olustur")
    c.add_argument("--dataset", required=True)
    c.set_defaults(fn=cmd_export_text)

    c = sub.add_parser("text-report", help="Metin dosyasi kalite raporu")
    c.add_argument("--path", required=True)
    c.add_argument("--task", choices=sorted(textclean.TASKS))
    c.set_defaults(fn=cmd_text_report)

    c = sub.add_parser("estimate", help="Kredi tahmini")
    c.add_argument("--items", type=int, required=True)
    c.add_argument("--labelled", action="store_true")
    c.add_argument("--no-publish", action="store_true")
    c.set_defaults(fn=cmd_estimate)

    c = sub.add_parser("hf-search", help="Hugging Face aday arama")
    c.add_argument("--query", required=True)
    c.add_argument("--limit", type=int, default=15)
    c.set_defaults(fn=cmd_hf_search)

    c = sub.add_parser("evren-check", help="EVREN katalogunda salt-okunur benzerlik kontrolu")
    c.add_argument("--query", required=True)
    c.add_argument("--limit", type=int, default=20)
    c.set_defaults(fn=cmd_evren_check)
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
