import zipfile, sys, json
from pathlib import Path
zips = sorted(Path(r"D:\EVREN-Data\exports").glob("text-mevzuat-tr-*.zip"))
z = zips[-1]
print("ZIP:", z.name, round(z.stat().st_size/1e6, 2), "MB")
with zipfile.ZipFile(z) as zf:
    names = zf.namelist()
    print("dosyalar:", names[:20])
    readme = zf.read("README.md").decode("utf-8")
    print("\n--- README (ilk 1600) ---\n", readme[:1600])
    line = zf.read("train.jsonl").decode("utf-8").splitlines()[0]
    print("\n--- ilk kayit ---\n", json.dumps(json.loads(line), ensure_ascii=False, indent=1)[:700])
    print("\n--- schema ---\n", zf.read("schema.json").decode("utf-8")[:500])
