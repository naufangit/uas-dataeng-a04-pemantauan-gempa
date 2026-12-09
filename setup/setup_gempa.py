"""
setup_gempa.py - Setup proyek UAS Data Engineering A04 (pemantauan gempa) di laptop ini.

  python setup_gempa.py db        -> siapkan database gempa_projek_uas + semua skema (sql/)
  python setup_gempa.py ingest    -> poll BMKG, ingestion 4 lembaga, data referensi
  python setup_gempa.py hop       -> daftarkan project ke Apache Hop + jalankan wf_referensi & wf_ingestion
  python setup_gempa.py verify    -> cek rekonsiliasi antar-lapisan + ringkasan
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path(os.environ["USERPROFILE"])
BASE = HOME / "Desktop" / "gempa_uas"
ING = BASE / "gempa_ingestion"
PRJ = BASE / "project_UAS_A04_DatEng"
HOP = HOME / "Desktop" / "apache-hop-client-2.19.0" / "hop"
PROJECT_NAME = "project_UAS_A04_DatEng"
DB = "gempa_projek_uas"
SQL_URUT = ["01_init.sql", "05_skema_hop.sql", "20_postgis_referensi.sql", "10_kpi_views.sql", "30_ops_sli.sql"]

sys.path.insert(0, str(ING / "ingestion"))
import ingest as ing  # noqa: E402  (load_dotenv, connect)
import psycopg2  # noqa: E402

os.chdir(ING)
ing.load_dotenv()


def log(m):
    print(f"[{dt.datetime.now():%H:%M:%S}] {m}", flush=True)


def conn(db):
    return psycopg2.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=db,
                            user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"])


def run(cmd, cwd=None):
    log("$ " + " ".join(cmd))
    p = subprocess.run(cmd, cwd=cwd or ING, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, encoding="utf-8", errors="replace")
    print(p.stdout, flush=True)
    log(f"kode keluar {p.returncode}")
    return p.returncode, p.stdout


def cmd_db():
    c = conn("postgres"); c.autocommit = True; cur = c.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DB,))
    if cur.fetchone():
        d = conn(DB); dc = d.cursor()
        # database lama (versi 'lanjutan') punya skema ref & view tambahan yang bentrok -> disimpan dengan nama lain
        dc.execute("SELECT count(*) FROM information_schema.schemata WHERE schema_name='ref'")
        lama = dc.fetchone()[0] > 0
        dc.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='raw' AND table_name='ref_sesar'")
        baru = dc.fetchone()[0] > 0
        d.close()
        if lama and not baru:
            nama = "gempa_projek_uas_lama_20261209"
            cur.execute("SELECT 1 FROM pg_database WHERE datname=%s", (nama,))
            if cur.fetchone():
                sys.exit(f"GAGAL: {nama} sudah ada, periksa manual.")
            cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()", (DB,))
            cur.execute(f'ALTER DATABASE {DB} RENAME TO {nama}')
            log(f"database lama disimpan sebagai {nama} (tidak dihapus)")
    cur.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DB,))
    if not cur.fetchone():
        cur.execute(f"CREATE DATABASE {DB} ENCODING 'UTF8' TEMPLATE template0")
        log(f"database {DB} dibuat")
    c.close()
    d = conn(DB)
    for f in SQL_URUT:
        sql = (ING / "sql" / f).read_text(encoding="utf-8")
        with d.cursor() as cur:
            cur.execute(sql)
        d.commit()
        log(f"OK {f}")
    with d.cursor() as cur:
        cur.execute("SELECT postgis_full_version()"); log(cur.fetchone()[0][:60])
        cur.execute("SELECT table_schema, count(*) FROM information_schema.tables WHERE table_schema IN "
                    "('raw','stg','dq','dim','mart','ops','util') GROUP BY 1 ORDER BY 1")
        log(f"objek per skema: {cur.fetchall()}")
    d.close()


def cmd_ingest():
    py = sys.executable
    kode = []
    kode.append(run([py, "scripts/poll_bmkg.py", "--once"])[0])
    kode.append(run([py, "ingestion/ingest.py", "init"])[0])
    # run pertama: tarik sejak 1 Nov 2026 supaya periode bersama dengan snapshot BMKG cukup panjang;
    # run berikutnya (dari workflow Hop) otomatis inkremental lewat watermark.
    kode.append(run([py, "ingestion/ingest.py", "run", "--start", "2026-11-01"])[0])
    kode.append(run([py, "scripts/load_referensi.py"])[0])
    kode.append(run([py, "ingestion/ingest.py", "report"])[0])
    log(f"kode: {kode}")
    if any(kode):
        sys.exit(1)


def daftar_project_hop():
    cfg_path = HOP / "config" / "hop-config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    pcs = cfg["projectsConfig"]["projectConfigurations"]
    ada = [p for p in pcs if p["projectName"] == PROJECT_NAME]
    entry = {"projectName": PROJECT_NAME, "projectHome": str(PRJ), "configFilename": "project-config.json",
             "readOnly": False, "group": None, "tags": [], "tagsAsDisplayString": ""}
    if ada and ada[0]["projectHome"] == str(PRJ):
        log("project Hop sudah terdaftar")
        return
    bak = cfg_path.with_name("hop-config.json.bak_20261209")
    if not bak.exists():
        shutil.copy2(cfg_path, bak)
    pcs[:] = [p for p in pcs if p["projectName"] != PROJECT_NAME] + [entry]
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    log(f"project Hop '{PROJECT_NAME}' didaftarkan -> {PRJ}")


def hop_run(wf):
    return run(["cmd", "/c", str(HOP / "hop-run.bat"), "-j", PROJECT_NAME, "-r", "local",
                "-f", str(PRJ / "workflow" / wf), "-l", "Basic"], cwd=HOP)


def cmd_hop():
    daftar_project_hop()
    hasil = {}
    for wf in sys.argv[2:] or ["wf_referensi.hwf", "wf_ingestion.hwf"]:
        k, out = hop_run(wf)
        err = [l for l in out.splitlines() if " - ERROR" in l or "ERROR (version" in l or "Exception" in l]
        hasil[wf] = (k, len(err))
        if err:
            log(f"{wf}: {len(err)} baris ERROR, contoh: {err[:3]}")
    log(f"hasil hop: {hasil}")
    if any(k or e for k, e in hasil.values()):
        sys.exit(1)


def cmd_verify():
    d = conn(DB); cur = d.cursor()
    cur.execute("SELECT cek, kiri, kanan, hasil FROM ops.v_rekonsiliasi_lapisan")
    rows = cur.fetchall()
    for r in rows:
        print(f"  {r[3]:<6} {r[0]:<55} {r[1]:>6} {r[2]:>6}")
    cur.execute("SELECT * FROM mart.v_kpi_ringkasan"); print("ringkasan:", cur.fetchone())
    cur.execute("SELECT source, status, count(*) FROM ops.run_manifest GROUP BY 1,2 ORDER BY 1,2"); print("manifest:", cur.fetchall())
    for t in ["stg.batas_wilayah", "stg.sesar", "dim.dim_wilayah_admin", "mart.fact_gempa_lokasi", "dq.quarantine", "dq.scorecard"]:
        cur.execute(f"SELECT count(*) FROM {t}"); print(f"  {t}: {cur.fetchone()[0]}")
    print("dashboard:", (ING / "dashboard" / "output" / "dashboard_gempa.html").exists())
    if any(r[3] != "LULUS" for r in rows):
        sys.exit(1)


if __name__ == "__main__":
    {"db": cmd_db, "ingest": cmd_ingest, "hop": cmd_hop, "verify": cmd_verify}[sys.argv[1]]()
