import sqlite3, collections, sys
c = sqlite3.connect(r"D:\EVREN-Data\state.sqlite")
c.row_factory = sqlite3.Row
print("downloads:", collections.Counter(r["status"] for r in c.execute("select status from downloads")))
print("assets:", collections.Counter(r["status"] for r in c.execute("select status from assets where dataset_id='img-commons-tr-cuisine'")))
for r in c.execute("select url,status,bytes_done,bytes_total from downloads where status<>'done' order by updated_at desc limit 5"):
    print(r["status"], r["bytes_done"], r["bytes_total"], r["url"][-70:])
