"""Metin veri seti icin NVIDIA ile OPSIYONEL zenginlestirme/denetim.

Varsayilan kapali. Her metin gonderilmez; yalnizca:
  * rastgele orneklem (--sample N), veya
  * dusuk guvenli/kisa kayitlar (--only-short)
NVIDIA_API_KEY yoksa hicbir sey yapmaz ve yerel sonuclari dondurur.

Kullanim:
  python scripts/enrich_text.py --dataset text-mevzuat-tr --sample 25
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evren_toolkit.config import settings
from evren_toolkit.db import Store
from evren_toolkit.nvidia import Client, NoKey

LABELS = ["anayasa", "ceza", "ceza_usul", "medeni", "borclar", "ticaret", "is",
          "kat_mulkiyeti", "kamu_personel", "diger"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="text-mevzuat-tr")
    ap.add_argument("--sample", type=int, default=20)
    ap.add_argument("--only-short", action="store_true")
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()

    mf = settings.dataset_dir(args.dataset) / "manifest.json"
    if not mf.exists():
        raise SystemExit("Manifest yok")
    items = json.loads(mf.read_text(encoding="utf-8"))["items"]
    store = Store()
    client = Client(store)
    if not client.available:
        print(json.dumps({"status": "skipped", "reason": "NVIDIA_API_KEY yok",
                          "note": "Yerel kalite kontrolleri zaten calisti."}, ensure_ascii=False))
        return

    rnd = random.Random(args.seed)
    pool = [r for r in items if r.get("label")]
    if args.only_short:
        pool = sorted(pool, key=lambda r: len(r["text"]))[: args.sample]
    else:
        pool = rnd.sample(pool, min(args.sample, len(pool)))

    results = []
    agree = 0
    for rec in pool:
        out = client.classify(rec["text"][:2500], LABELS)
        ok = out.get("label") == rec["label"]
        agree += ok
        results.append({"id": rec["id"], "gold": rec["label"], "pred": out.get("label"),
                        "confidence": out.get("confidence"), "agree": ok,
                        "cached": out.get("cached")})
    out_path = settings.reports / f"nvidia_text_audit_{args.dataset}.json"
    out_path.write_text(json.dumps({
        "model": client.model,
        "sample": len(pool),
        "agreement": round(agree / max(len(pool), 1), 3),
        "api_calls_used": store.api_stats(24),
        "results": results,
        "caveat": "Orneklemelidir; tum korpus LLM'e gonderilmedi.",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"sample": len(pool), "agreement": round(agree / max(len(pool), 1), 3),
                      "report": str(out_path)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
