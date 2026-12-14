import sqlite3
c = sqlite3.connect(r"D:\EVREN-Data\state.sqlite")
c.row_factory = sqlite3.Row
rows = list(c.execute("select url, bytes_done, bytes_total, status, updated_at from downloads order by updated_at desc limit 15"))
for r in rows:
    print(r["status"], r["bytes_done"], r["bytes_total"], r["url"][:110])
print("total downloads:", c.execute("select count(*) from downloads").fetchone()[0])
print("assets:", c.execute("select status, count(*) n from assets group by status").fetchall())
