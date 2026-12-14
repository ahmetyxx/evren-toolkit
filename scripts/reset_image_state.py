import sqlite3
c = sqlite3.connect(r"D:\EVREN-Data\state.sqlite")
c.execute("delete from downloads")
c.execute("delete from assets where dataset_id='img-commons-tr-cuisine'")
c.execute("delete from review where dataset_id='img-commons-tr-cuisine'")
c.commit()
print("cleared")
