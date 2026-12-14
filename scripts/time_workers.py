import time, sys
sys.path.insert(0, r"D:\EVREN-Toolkit")
from pathlib import Path
from evren_toolkit import sources
from evren_toolkit.db import Store

rows = sources.commons_manifest("Category:Sarma", depth=0, limit=12)
ok = [r for r in rows if r["license_ok"] and r["is_photo"]][:4]
store = Store()
dst = Path(r"D:\EVREN-Data\work\timing3")
dst.mkdir(parents=True, exist_ok=True)
for w in (1, 4):
    t0 = time.time()
    kept = sources.download_commons(ok, "timing3", dst, store, per_class=4, max_px=1280,
                                    require_confident=False, workers=w)
    print("workers", w, "kept", len(kept), "elapsed", round(time.time() - t0, 2), flush=True)
    for p in dst.rglob("*.jpg"):
        p.unlink()
    dst = Path(dst)  # ayni klasor
