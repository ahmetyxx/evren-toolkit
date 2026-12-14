import time, sys
sys.path.insert(0, r"D:\EVREN-Toolkit")
from pathlib import Path
from evren_toolkit import sources
from evren_toolkit.db import Store

rows = sources.commons_manifest("Category:Sarma", depth=0, limit=30)
ok = [r for r in rows if r["license_ok"] and r["is_photo"]]
print("rows", len(rows), "ok", len(ok), flush=True)
store = Store()
dst = Path(r"D:\EVREN-Data\work\timing2")
dst.mkdir(parents=True, exist_ok=True)
t0 = time.time()
kept = sources.download_commons(ok[:10], "timing2", dst, store, per_class=10, max_px=1280,
                                require_confident=False)
dt = time.time() - t0
print("kept", len(kept), "elapsed", round(dt, 1), "per_item", round(dt / max(len(kept), 1), 2), flush=True)
