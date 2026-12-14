"""Gorsel ve metin hatlarini olcekte kosturup olcum yapar (5K hedefi simulasyonu).

Kullanim:
  python scripts/benchmark_scale.py --images 300 --text-repeat 5
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
import tracemalloc
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evren_toolkit import imageclean, textclean


def bench_images(n: int, src: Path, work: Path) -> dict:
    from PIL import Image
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    files = sorted(src.rglob("*.jpg"))[:n]
    t0 = time.time()
    for i, f in enumerate(files):
        shutil.copy2(f, work / f"{i:05d}.jpg")
    tracemalloc.start()
    report = imageclean.scan_images(work)
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "files": report["files"],
        "status": report["status"],
        "duplicates": len(report["duplicates"]),
        "elapsed_s": round(time.time() - t0, 1),
        "sec_per_image": round((time.time() - t0) / max(len(files), 1), 4),
        "peak_mb": round(peak / 1e6, 1),
    }


def bench_text(records: list[dict], repeats: int) -> dict:
    batch = []
    for r in range(repeats):
        for rec in records:
            batch.append({**rec, "id": f"{rec['id']}-r{r}"})
    t0 = time.time()
    tracemalloc.start()
    _, _ = textclean.dedupe_texts(batch)
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rep = textclean.build_text_report(batch, "classification")
    return {
        "records": len(batch),
        "elapsed_s": round(time.time() - t0, 1),
        "peak_mb": round(peak / 1e6, 1),
        "kept": rep["kept"],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", type=int, default=300)
    ap.add_argument("--text-repeat", type=int, default=5)
    args = ap.parse_args()
    src = Path("D:/EVREN-Data/work/img-commons-tr-cuisine/images")
    out = {}
    if src.exists() and any(src.rglob("*.jpg")):
        out["images"] = bench_images(args.images, src, Path("D:/EVREN-Data/work/bench-images"))
    mf = Path("D:/EVREN-Data/work/text-mevzuat-tr/manifest.json")
    if mf.exists():
        recs = json.loads(mf.read_text(encoding="utf-8"))["items"][:1000]
        out["text"] = bench_text(recs, args.text_repeat)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
