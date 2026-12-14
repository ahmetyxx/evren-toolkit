import sys, time
sys.path.insert(0, r"D:\EVREN-Toolkit")
import requests
from evren_toolkit.sources import _download_session

# trace_one'daki 3. satirin URL'sini bul
import evren_toolkit.sources as S
rows = S.commons_manifest("Category:Sarma", depth=0, limit=6)
ok = [r for r in rows if r["license_ok"] and r["is_photo"]][:3]
for r in ok:
    u = r.get("thumb_url") or r["url"]
    print(r["title"], r["width"], r["height"], u[-50:])
url = (ok[2].get("thumb_url") or ok[2]["url"])
s = _download_session()
t0 = time.time()
r = s.head(url, timeout=(10, 20), allow_redirects=True)
print("HEAD", r.status_code, r.headers.get("content-length"), r.headers.get("content-type"),
      "t", round(time.time()-t0,2))
