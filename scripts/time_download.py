import time, sys
sys.path.insert(0, r"D:\EVREN-Toolkit")
from pathlib import Path
from evren_toolkit import sources
from evren_toolkit.db import Store

t0=time.time()
rows = sources.commons_manifest("Category:Baklava", depth=0, limit=10)
print("manifest", round(time.time()-t0,2), "rows", len(rows))
store = Store()
dst = Path(r"D:\EVREN-Data\work\timing")
dst.mkdir(parents=True, exist_ok=True)
for r in rows[:3]:
    t1=time.time()
    kept = sources.download_commons([r], "timing", dst, store, per_class=1, max_px=1280, require_confident=False)
    print("dl", round(time.time()-t1,2), "kept", bool(kept), (r.get("thumb_url") or "")[:60])
