"""Cek kondisi PostgreSQL di laptop: versi, database, PostGIS, isi gempa_projek_uas."""
import os, sys
from pathlib import Path
import psycopg2

env = Path(sys.argv[1])
for line in env.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ[k.strip()] = v.strip()

def conn(db):
    return psycopg2.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=db,
                            user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"])

c = conn("postgres"); c.autocommit = True; cur = c.cursor()
cur.execute("select version()"); print(cur.fetchone()[0])
cur.execute("select datname from pg_database order by 1"); print("DB:", [r[0] for r in cur.fetchall()])
cur.execute("select name, default_version, installed_version from pg_available_extensions where name like 'postgis%'")
print("postgis available:", cur.fetchall())
cur.execute("select 1 from pg_database where datname='gempa_projek_uas'")
if cur.fetchone():
    d = conn("gempa_projek_uas"); dc = d.cursor()
    dc.execute("""select table_schema, table_name, table_type from information_schema.tables
                  where table_schema not in ('pg_catalog','information_schema','tiger','topology') order by 1,2""")
    rows = dc.fetchall()
    for s, t, ty in rows:
        n = ""
        if ty == "BASE TABLE":
            try:
                dc.execute(f'select count(*) from "{s}"."{t}"'); n = dc.fetchone()[0]
            except Exception as e:
                d.rollback(); n = f"ERR {e}"
        print(f"  {s}.{t} [{ty}] {n}")
    dc.execute("select extname, extversion from pg_extension"); print("ext:", dc.fetchall())
    dc.execute("select n.nspname, p.proname from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='util'")
    print("util funcs:", dc.fetchall())
print("OK")
