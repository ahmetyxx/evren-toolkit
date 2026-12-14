import sqlite3, collections, time
c = sqlite3.connect(r"D:\EVREN-Data\state.sqlite")
c.row_factory = sqlite3.Row
print("now", time.strftime("%H:%M:%S"))
print("downloads:", collections.Counter(r["status"] for r in c.execute("select status from downloads")))
rows = list(c.execute("select url,status,bytes_done,bytes_total,updated_at from downloads order by updated_at desc limit 8"))
for r in rows:
    print(time.strftime("%H:%M:%S", time.localtime(r["updated_at"])), r["status"], r["bytes_done"], r["bytes_total"], r["url"][-60:])
