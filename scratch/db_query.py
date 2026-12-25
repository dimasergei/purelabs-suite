import sqlite3
import glob
import os

os.chdir("/opt/purelabs-suite")
dbs = ["seo_engine/data/accounts.db"] + sorted(glob.glob("autopilot/data/*.db"))
for db in dbs:
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        tables = [r[0] for r in con.execute(
            "select name from sqlite_master where type='table'")]
        if "accounts" in tables:
            rows = con.execute(
                "select platform,status,count(*) from accounts group by 1,2").fetchall()
            print(f"DB {db} accounts:", rows)
        if "jobs" in tables:
            rows = con.execute(
                "select tier,status,count(*) from jobs group by 1,2").fetchall()
            print(f"DB {db} jobs:", rows)
        con.close()
    except Exception as exc:
        print(f"ERR {db}: {exc}")
print("QUERY_DONE")
