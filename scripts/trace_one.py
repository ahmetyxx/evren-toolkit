import time, sys
sys.path.insert(0, r"D:\EVREN-Toolkit")
from pathlib import Path
from PIL import Image, ImageOps
import evren_toolkit.sources as S
from evren_toolkit.db import Store

rows = S.commons_manifest("Category:Sarma", depth=0, limit=6)
ok = [r for r in rows if r["license_ok"] and r["is_photo"]][:3]
store = Store()
dst = Path(r"D:\EVREN-Data\work\timing5")
dst.mkdir(parents=True, exist_ok=True)
for r in ok:
    url = r.get("thumb_url") or r["url"]
    target = dst / "x.jpg"
    pt = dst / ("x_" + str(abs(hash(url)) % 99999) + ".orig.jpg")
    t0 = time.time()
    raw = S.download_resumable(url, pt, "timing5", store)
    t1 = time.time()
    with Image.open(raw) as im:
        im = ImageOps.exif_transpose(im)
        im.load()
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        if max(im.size) > 1280:
            im.thumbnail((1280, 1280), Image.LANCZOS)
        im.save(target, "JPEG", quality=88, optimize=True)
    t2 = time.time()
    print("dl", round(t1-t0,2), "pil", round(t2-t1,2), "size", im.size, flush=True)
    raw.unlink(missing_ok=True)
    target.unlink(missing_ok=True)
