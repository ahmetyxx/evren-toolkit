"""Kategori kesfi: hangi Commons kategorileri kac lisansli fotograf veriyor?

Kullanim: python scripts/probe_categories.py configs/cuisine_categories.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evren_toolkit import sources


def main() -> None:
    cfg_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "configs" / "cuisine_categories.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    out = {}
    for label, spec in cfg.items():
        try:
            rows = sources.commons_manifest(spec["cat"], depth=1, limit=250, keywords=spec.get("kw"))
            ok = [r for r in rows if r["license_ok"] and r["is_photo"] and r.get("label_confident", True)]
            out[label] = {"cat": spec["cat"], "listed": len(rows), "ok": len(ok)}
        except Exception as e:
            out[label] = {"cat": spec["cat"], "error": str(e)[:120]}
        print(f"{label:16} {out[label]}", flush=True)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
