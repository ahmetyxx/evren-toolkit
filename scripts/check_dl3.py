import sqlite3, collections
c = sqlite3.connect(r"D:\EVREN-Data\state.sqlite")
c.row_factory = sqlite3.Row
print("downloads:", collections.Counter(r["status"] for r in c.execute("select status from downloads")))
print("assets:", collections.Counter(r["status"] for r in c.execute("select status from assets")))
for r in c.execute("select url,status,bytes_done,bytes_total from downloads where status<>'done' limit 10"):
    print(r["status"], r["bytes_done"], r["bytes_total"], r["url"][:90])
for r in c.execute("select path,status,reasons from assets where dataset_id='img-commons-tr-cuisine' limit 10"):
    print("asset", r["status"], r["reasons"], r["path"][-40:])
