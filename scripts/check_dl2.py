import sqlite3, collections
c = sqlite3.connect(r"D:\EVREN-Data\state.sqlite")
c.row_factory = sqlite3.Row
rows = list(c.execute("select url, status, bytes_done, bytes_total from downloads"))
print("downloads:", len(rows), collections.Counter(r["status"] for r in rows))
for r in rows:
    if r["status"] != "done":
        print(r["status"], r["bytes_done"], r["bytes_total"], r["url"][:100])
