import time, sys, logging
sys.path.insert(0, r"D:\EVREN-Toolkit")
from pathlib import Path
import evren_toolkit.sources as S
from evren_toolkit.db import Store

# enstrumante: her denemeyi logla
orig = S.download_resumable
def traced(url, target, dataset_id, store, **kw):
    t0 = time.time()
    try:
        return orig(url, target, dataset_id, store, **kw)
    finally:
        print("RESUME", round(time.time()-t0, 2), "s", url[-60:], flush=True)
S.download_resumable = traced

rows = S.commons_manifest("Category:Sarma", depth=0, limit=8)
ok = [r for r in rows if r["license_ok"] and r["is_photo"]][:3]
store = Store()
dst = Path(r"D:\EVREN-Data\work\timing4")
dst.mkdir(parents=True, exist_ok=True)
t0 = time.time()
kept = S.download_commons(ok, "timing4", dst, store, per_class=3, max_px=1280, require_confident=False, workers=1)
print("total", round(time.time()-t0,2), "kept", len(kept))
