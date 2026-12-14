import json, sys
from pathlib import Path
sys.path.insert(0, r"D:\EVREN-Toolkit")
ds = Path(r"D:\EVREN-Data\work\img-commons-tr-cuisine")
m = json.loads((ds / "clean_manifest.json").read_text(encoding="utf-8"))
print("== pide ==")
for r in m["images"]:
    if Path(r["path"]).parent.name == "pide":
        print("  ", r.get("title"), "|", (r.get("description") or "")[:80])
print("== simit ==")
for r in m["images"]:
    if Path(r["path"]).parent.name == "simit":
        print("  ", r.get("title"))
