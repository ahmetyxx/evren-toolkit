import json, re, sys
from pathlib import Path
sys.path.insert(0, r"D:\EVREN-Toolkit")
from evren_toolkit.privacy import scan_text
p = Path(r"D:\EVREN-Data\work\text-mevzuat-tr\manifest.json")
m = json.loads(p.read_text(encoding="utf-8"))
n=0
for r in m["items"]:
    fs = scan_text(r["text"])
    hits = [f for f in fs if f.kind in ("phone","card","plate","ip")]
    if hits:
        n+=1
        print(r["id"], [(f.kind, f.value) for f in hits])
        for f in hits:
            print("   ...", r["text"][max(0,f.start-90):f.end+60].replace("\n"," "))
        if n>=12: break
