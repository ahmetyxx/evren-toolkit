"""Kategori slug'i ile config etiketi uyusmayan klasorleri duzeltir.

Ornek: Category:Turkish coffee -> klasor 'turkish-coffee', beklenen sinif 'turk-kahvesi'.
Manifest'teki local_path ve url kayitlari da guncellenir (ATTRIBUTION bozulmasin).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evren_toolkit import sources
from evren_toolkit.config import settings

DATASET_ID = "img-commons-tr-cuisine"
RENAMES = {
    "turkish-coffee": "turk-kahvesi",
    "doner-kebab": "doner",
}


def main() -> None:
    ds = settings.dataset_dir(DATASET_ID)
    images = ds / "images"
    changed = {}
    for old, new in RENAMES.items():
        src, dst = images / old, images / new
        if src.exists() and not dst.exists():
            src.rename(dst)
            changed[old] = new
    print("klasor yeniden adlandirildi:", changed)

    for name in ("raw_manifest.json", "clean_manifest.json"):
        p = ds / name
        if not p.exists():
            continue
        m = json.loads(p.read_text(encoding="utf-8"))
        n = 0
        for row in m.get("images", []):
            for key in ("local_path", "path"):
                v = row.get(key)
                if not v:
                    continue
                for old, new in RENAMES.items():
                    if f"{chr(92)}{old}{chr(92)}" in v or f"/{old}/" in v:
                        row[key] = v.replace(f"{chr(92)}{old}{chr(92)}", f"{chr(92)}{new}{chr(92)}") \
                                     .replace(f"/{old}/", f"/{new}/")
                        n += 1
                        break
        p.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{name}: {n} yol guncellendi")


if __name__ == "__main__":
    main()
