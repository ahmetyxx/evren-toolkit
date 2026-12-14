import json, sys, random
from pathlib import Path
sys.path.insert(0, r"D:\EVREN-Toolkit")
from PIL import Image

ds = Path(r"D:\EVREN-Data\work\img-commons-tr-cuisine")
m = json.loads((ds / "clean_manifest.json").read_text(encoding="utf-8"))
keep = [r for r in m["images"] if r["status"] == "keep"]
rnd = random.Random(3)
sample = rnd.sample(keep, 16)
cols, cell = 4, 240
sheet = Image.new("RGB", (cols * cell, 4 * (cell + 16)), (18, 26, 42))
from PIL import ImageDraw
d = ImageDraw.Draw(sheet)
for i, r in enumerate(sample):
    try:
        im = Image.open(r["path"]).convert("RGB")
        im.thumbnail((cell - 8, cell - 8))
    except Exception:
        continue
    x, y = (i % cols) * cell, (i // cols) * (cell + 16)
    sheet.paste(im, (x + 4, y + 4))
    d.text((x + 5, y + cell - 6), Path(r["path"]).parent.name, fill=(200, 230, 255))
out = Path(r"D:\EVREN-Toolkit\reports\sample_grid.jpg")
sheet.save(out, "JPEG", quality=85)
print("yazildi:", out, sheet.size)
