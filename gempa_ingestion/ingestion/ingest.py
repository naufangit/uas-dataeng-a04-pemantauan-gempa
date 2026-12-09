#!/usr/bin/env python3
"""
ingest.py - Pipeline INGESTION (tahap 1) Pemantauan Gempa Indonesia.

Memuat data mentah dari 4 lembaga ke PostgreSQL (skema raw), dan mencatat
setiap run di ops.run_manifest. Belum ada pembersihan (itu tahap staging/DQ).

  BMKG  : membaca file snapshot hasil poll_bmkg.py (data_raw/bmkg/...)
  USGS  : API FDSN (GeoJSON)   inkremental dengan watermark
  EMSC  : API FDSN (JSON)      inkremental dengan watermark
  GFZ   : API FDSN (teks '|')  inkremental dengan watermark

Perintah
--------
  python ingest.py init                # buat skema/tabel (sql/01_init.sql)
  python ingest.py run                 # jalankan semua sumber
  python ingest.py run usgs emsc       # hanya sumber tertentu
  python ingest.py report              # ringkasan run terakhir + jumlah baris

Konfigurasi database lewat file .env (lihat .env.example) atau variabel
lingkungan PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD.

Atribusi: BMKG; USGS; EMSC (CC BY 4.0); GFZ GEOFON.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2
from psycopg2.extras import Json, execute_values

# Pakai penyimpanan sertifikat sistem (Windows/macOS) untuk HTTPS. Perlu karena sebagian server
# (mis. GFZ) tidak mengirim sertifikat perantara lengkap, sehingga Python polos gagal memverifikasi.
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ["bmkg", "usgs", "emsc", "gfz"]
BMKG_ENDPOINTS = ["autogempa", "gempaterkini", "gempadirasakan"]
DEFAULT_URLS = {
    "usgs": "https://earthquake.usgs.gov/fdsnws/event/1/query",
    "emsc": "https://www.seismicportal.eu/fdsnws/event/1/query",
    "gfz": "https://geofon.gfz.de/fdsnws/event/1/query",
}
API_FORMAT = {"usgs": "geojson", "emsc": "json", "gfz": "text"}
BBOX = {"minlatitude": -11, "maxlatitude": 6, "minlongitude": 94, "maxlongitude": 142}
USER_AGENT = "UAS-DataEngineering-Kelompok4/0.1 (tugas kuliah)"


# --------------------------------------------------------------------------
# Utilitas umum
# --------------------------------------------------------------------------
def utcnow():
    return datetime.now(timezone.utc)


def log(msg):
    print(f"[{utcnow().strftime('%H:%M:%S')}] {msg}", flush=True)


def load_dotenv():
    """Baca .env sederhana (tanpa pustaka tambahan)."""
    for p in (Path.cwd() / ".env", ROOT / ".env"):
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return


def connect():
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=os.getenv("PGPORT", "5432"),
        dbname=os.getenv("PGDATABASE", "gempa"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", ""),
    )


def canonical_hash(obj):
    s = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def parse_iso(s):
    """ISO-8601 -> datetime UTC. Menerima 'Z', pecahan detik panjang/pendek, tanpa zona (dianggap UTC)."""
    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?(.*)$", s)
    if not m:
        raise ValueError(f"format waktu tidak dikenali: {s!r}")
    base, frac, tz = m.groups()
    frac = (frac or ".0")[1:7].ljust(6, "0")
    dt = datetime.fromisoformat(f"{base}.{frac}{tz or '+00:00'}")
    return dt.astimezone(timezone.utc)


def fetch(url, timeout=60, retries=3, backoff=5):
    """GET dengan retry. Kembalikan bytes (kosong bila HTTP 204). Gagal -> RuntimeError."""
    last = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.reason}"
            if 400 <= e.code < 500 and e.code != 429:
                break                              # salah permintaan: tidak perlu retry
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
        if attempt < retries:
            time.sleep(backoff * attempt)
    raise RuntimeError(f"gagal mengambil {url} -> {last}")


# --------------------------------------------------------------------------
# Pembaca sumber: tiap fungsi mengembalikan dict standar
#   records : list of dict(key, hash, payload, raw_line?)
#   max_time: waktu kejadian terbesar (untuk watermark) atau None
#   api_count: jumlah yang dilaporkan API (atau None)
# --------------------------------------------------------------------------
def parse_usgs(body):
    data = json.loads(body.decode("utf-8"))
    feats = data["features"]
    recs, times = [], []
    for f in feats:
        recs.append({"key": f.get("id"), "hash": canonical_hash(f), "payload": f})
        times.append(datetime.fromtimestamp(f["properties"]["time"] / 1000, tz=timezone.utc))
    return {"records": recs, "max_time": max(times) if times else None,
            "api_count": (data.get("metadata") or {}).get("count")}


def parse_emsc(body):
    data = json.loads(body.decode("utf-8"))
    feats = data["features"]
    recs, times = [], []
    for f in feats:
        key = f.get("id") or (f.get("properties") or {}).get("unid")
        recs.append({"key": key, "hash": canonical_hash(f), "payload": f})
        times.append(parse_iso(f["properties"]["time"]))
    return {"records": recs, "max_time": max(times) if times else None,
            "api_count": (data.get("metadata") or {}).get("count")}


def parse_gfz(body):
    text = body.decode("utf-8").strip("\r\n")
    if not text.strip():
        return {"records": [], "max_time": None, "api_count": 0}
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines[0].startswith("#"):
        raise ValueError("header GFZ (#EventID|Time|...) tidak ditemukan")
    header = [h.strip() for h in lines[0].lstrip("#").split("|")]
    recs, times = [], []
    i_author, i_contrib = header.index("Author"), header.index("Contributor")
    left_h, mid_h, right_h = header[:i_author], header[i_author:i_contrib], header[i_contrib:]
    for ln in lines[1:]:
        vals = ln.split("|")
        if len(vals) == len(header):
            payload = dict(zip(header, vals))
        elif len(left_h) + len(right_h) <= len(vals) < len(header):
            # Temuan data nyata: sebagian baris GFZ kehilangan satu kolom di tengah (Author/Catalog
            # kosong). Kolom kiri (EventID..Depth) dan kanan (Contributor..EventType) tetap
            # sejajar, jadi dipetakan dari kedua ujung; kolom tengah disimpan apa adanya.
            k = len(vals) - len(left_h) - len(right_h)
            payload = dict(zip(left_h, vals[:len(left_h)]))
            payload["Author_Catalog_mid"] = vals[len(left_h):len(left_h) + k]
            payload.update(zip(right_h, vals[len(vals) - len(right_h):]))
            payload["_column_count"] = len(vals)          # penanda baris tidak standar
        else:
            raise ValueError(f"jumlah kolom GFZ tidak terduga ({len(vals)} vs {len(header)}): {ln[:80]}")
        recs.append({"key": payload.get("EventID"), "hash": canonical_hash(payload),
                     "payload": payload, "raw_line": ln})
        times.append(parse_iso(payload["Time"]))
    return {"records": recs, "max_time": max(times) if times else None,
            "api_count": len(recs)}


PARSERS = {"usgs": parse_usgs, "emsc": parse_emsc, "gfz": parse_gfz}


def bmkg_records(data):
    """Infogempa.gempa bisa objek (autogempa) atau list (lainnya)."""
    g = data["Infogempa"]["gempa"]
    return [g] if isinstance(g, dict) else list(g)


# --------------------------------------------------------------------------
# Penulisan ke database
# --------------------------------------------------------------------------
def insert_rows(cur, sql, rows):
    """execute_values + RETURNING agar tahu berapa baris benar-benar masuk."""
    if not rows:
        return 0
    out = execute_values(cur, sql, rows, fetch=True)
    return len(out)


SQL_API = {
    "usgs": "INSERT INTO raw.usgs_event (run_id, source_url, record_key, record_hash, payload) "
            "VALUES %s ON CONFLICT (record_hash) DO NOTHING RETURNING 1",
    "emsc": "INSERT INTO raw.emsc_event (run_id, source_url, record_key, record_hash, payload) "
            "VALUES %s ON CONFLICT (record_hash) DO NOTHING RETURNING 1",
    "gfz": "INSERT INTO raw.gfz_event (run_id, source_url, record_key, record_hash, payload, raw_line) "
           "VALUES %s ON CONFLICT (record_hash) DO NOTHING RETURNING 1",
}
SQL_BMKG = ("INSERT INTO raw.bmkg_event (run_id, endpoint, source_file, record_hash, payload) "
            "VALUES %s ON CONFLICT (endpoint, record_hash) DO NOTHING RETURNING 1")


def manifest_start(conn, run_id, source, request_info, w_start=None, w_end=None):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ops.run_manifest (run_id, source, started_at, status, request_info, window_start, window_end) "
            "VALUES (%s,%s,%s,'running',%s,%s,%s)",
            (run_id, source, utcnow(), request_info, w_start, w_end))
    conn.commit()


def manifest_finish(cur, run_id, source, status, fetched=None, inserted=None, dup=None,
                    api_count=None, reconciled=None, error=None):
    cur.execute(
        "UPDATE ops.run_manifest SET finished_at=%s, status=%s, rows_fetched=%s, rows_inserted=%s, "
        "rows_duplicate=%s, api_count=%s, reconciled=%s, error=%s WHERE run_id=%s AND source=%s",
        (utcnow(), status, fetched, inserted, dup, api_count, reconciled, error, run_id, source))


def reconcile(fetched, inserted, dup, api_count):
    ok = fetched == inserted + dup
    if api_count is not None:
        ok = ok and (api_count == fetched)
    return ok


# --------------------------------------------------------------------------
# Ingestion per sumber
# --------------------------------------------------------------------------
def ingest_bmkg(conn, run_id, args):
    base = Path(args.bmkg_dir)
    manifest_start(conn, run_id, "bmkg", f"folder {base}")
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT file_name FROM ops.ingested_file")
            done = {r[0] for r in cur.fetchall()}
            fetched = inserted = new_files = 0
            for ep in BMKG_ENDPOINTS:
                for f in sorted((base / ep).glob("*.json")):
                    name = f"{ep}/{f.name}"
                    if name in done:
                        continue
                    body = f.read_bytes()
                    recs = bmkg_records(json.loads(body.decode("utf-8")))
                    rows = [(run_id, ep, name, canonical_hash(r), Json(r, dumps=lambda o: json.dumps(o, ensure_ascii=False)))
                            for r in recs]
                    inserted += insert_rows(cur, SQL_BMKG, rows)
                    fetched += len(rows)
                    new_files += 1
                    cur.execute("INSERT INTO ops.ingested_file (file_name, sha256, record_count, run_id) "
                                "VALUES (%s,%s,%s,%s)",
                                (name, hashlib.sha256(body).hexdigest(), len(rows), run_id))
            dup = fetched - inserted
            ok = reconcile(fetched, inserted, dup, None)
            cur.execute("UPDATE ops.run_manifest SET request_info=%s WHERE run_id=%s AND source='bmkg'",
                        (f"{new_files} file baru dari {base}", run_id))
            manifest_finish(cur, run_id, "bmkg", "success", fetched, inserted, dup, None, ok)
        conn.commit()
        log(f"bmkg  : {new_files} file baru, {fetched} record, {inserted} masuk, {dup} duplikat, rekonsiliasi={'OK' if ok else 'GAGAL'}")
        return True
    except Exception as e:
        return fail(conn, run_id, "bmkg", e)


def ingest_api(conn, run_id, source, args):
    base_url = getattr(args, f"{source}_url") or DEFAULT_URLS[source]
    now = utcnow()
    with conn.cursor() as cur:
        cur.execute("SELECT last_event_time FROM ops.watermark WHERE source=%s", (source,))
        row = cur.fetchone()
    if args.start:
        w_start = datetime.fromisoformat(args.start).replace(tzinfo=timezone.utc)
    elif row:
        w_start = row[0] - timedelta(days=args.lookback_days)     # jendela ulang: tangkap revisi
    else:
        w_start = now - timedelta(days=args.days)
    w_end = datetime.fromisoformat(args.end).replace(tzinfo=timezone.utc) if args.end else now + timedelta(days=1)

    params = {"format": API_FORMAT[source],
              "starttime": w_start.strftime("%Y-%m-%dT%H:%M:%S"),
              "endtime": w_end.strftime("%Y-%m-%dT%H:%M:%S"),
              "minmagnitude": args.minmag, **BBOX}
    url = base_url + "?" + urllib.parse.urlencode(params)
    manifest_start(conn, run_id, source, url, w_start, w_end)
    try:
        body = fetch(url)
        # simpan salinan respons mentah (bukti + bisa diputar ulang)
        landing = Path(args.landing_dir) / source
        landing.mkdir(parents=True, exist_ok=True)
        ext = "txt" if source == "gfz" else "json"
        (landing / f"{source}_{now.strftime('%Y%m%dT%H%M%SZ')}.{ext}").write_bytes(body)

        parsed = PARSERS[source](body)
        recs = parsed["records"]
        if source == "gfz":
            rows = [(run_id, url, r["key"], r["hash"], Json(r["payload"]), r["raw_line"]) for r in recs]
        else:
            rows = [(run_id, url, r["key"], r["hash"],
                     Json(r["payload"], dumps=lambda o: json.dumps(o, ensure_ascii=False))) for r in recs]
        with conn.cursor() as cur:
            inserted = insert_rows(cur, SQL_API[source], rows)
            fetched = len(rows)
            dup = fetched - inserted
            ok = reconcile(fetched, inserted, dup, parsed["api_count"])
            if parsed["max_time"]:
                cur.execute(
                    "INSERT INTO ops.watermark (source, last_event_time, run_id) VALUES (%s,%s,%s) "
                    "ON CONFLICT (source) DO UPDATE SET last_event_time = GREATEST(ops.watermark.last_event_time, EXCLUDED.last_event_time), "
                    "updated_at = now(), run_id = EXCLUDED.run_id",
                    (source, parsed["max_time"], run_id))
            manifest_finish(cur, run_id, source, "success", fetched, inserted, dup, parsed["api_count"], ok)
        conn.commit()
        log(f"{source:<6}: {fetched} record (API melaporkan {parsed['api_count']}), {inserted} masuk, "
            f"{dup} duplikat, rekonsiliasi={'OK' if ok else 'GAGAL'}")
        return True
    except Exception as e:
        return fail(conn, run_id, source, e)


def fail(conn, run_id, source, err):
    conn.rollback()                                   # data run ini dibatalkan, tidak setengah-setengah
    msg = f"{type(err).__name__}: {err}"
    with conn.cursor() as cur:
        manifest_finish(cur, run_id, source, "failed", error=msg[:1000])
    conn.commit()
    log(f"{source:<6}: GAGAL -> {msg}")
    return False


# --------------------------------------------------------------------------
# Perintah CLI
# --------------------------------------------------------------------------
def cmd_init(conn, args):
    sql = (ROOT / "sql" / "01_init.sql").read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()
    log("skema raw + ops siap.")
    # PostGIS belum dipakai di tahap ingestion; hanya dicek untuk tahap berikutnya.
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        conn.commit()
        log("PostGIS tersedia.")
    except Exception as e:
        conn.rollback()
        log("PERINGATAN: PostGIS belum bisa diaktifkan (dibutuhkan tahap spasial nanti). "
            f"Detail: {str(e).splitlines()[0]}")


def cmd_run(conn, args):
    run_id = uuid.uuid4().hex[:12]
    wanted = args.sources or SOURCES
    bad = [s for s in wanted if s not in SOURCES]
    if bad:
        sys.exit(f"sumber tidak dikenal: {bad}. Pilihan: {SOURCES}")
    log(f"run {run_id} -> {', '.join(wanted)}")
    results = []
    for s in wanted:
        results.append(ingest_bmkg(conn, run_id, args) if s == "bmkg" else ingest_api(conn, run_id, s, args))
    if not all(results):
        log("Selesai dengan kegagalan (lihat ops.run_manifest).")
        sys.exit(1)
    log("Selesai.")


def fmt(v):
    return "-" if v is None else str(v)


def cmd_report(conn, args):
    with conn.cursor() as cur:
        cur.execute("SELECT run_id, source, status, rows_fetched, rows_inserted, rows_duplicate, reconciled, "
                    "to_char(started_at AT TIME ZONE 'UTC','YYYY-MM-DD HH24:MI:SS'), coalesce(left(error,60),'') "
                    "FROM ops.run_manifest ORDER BY started_at DESC, source LIMIT 20")
        print("\nRun terakhir (UTC):")
        print(f"{'run_id':<13}{'sumber':<7}{'status':<9}{'fetch':>6}{'masuk':>7}{'dup':>5} {'cocok':<6}{'waktu':<20} error")
        for r in cur.fetchall():
            print(f"{r[0]:<13}{r[1]:<7}{r[2]:<9}{fmt(r[3]):>6}{fmt(r[4]):>7}{fmt(r[5]):>5} "
                  f"{str(r[6]) if r[6] is not None else '-':<6}{r[7]:<20} {r[8]}")
        print("\nJumlah baris raw:")
        for t in ("bmkg_event", "usgs_event", "emsc_event", "gfz_event"):
            cur.execute(f"SELECT count(*) FROM raw.{t}")
            print(f"  raw.{t:<12} {cur.fetchone()[0]}")
        cur.execute("SELECT source, to_char(last_event_time AT TIME ZONE 'UTC','YYYY-MM-DD HH24:MI:SS') FROM ops.watermark ORDER BY source")
        print("\nWatermark:")
        for r in cur.fetchall():
            print(f"  {r[0]:<6} {r[1]} UTC")


def main():
    load_dotenv()
    ap = argparse.ArgumentParser(description="Ingestion data gempa ke PostgreSQL (raw).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="buat skema dan tabel")
    sub.add_parser("report", help="ringkasan run dan jumlah baris")
    r = sub.add_parser("run", help="jalankan ingestion")
    r.add_argument("sources", nargs="*", metavar="sumber",
                   help="bmkg usgs emsc gfz (kosong = semua)")
    r.add_argument("--bmkg-dir", default="data_raw/bmkg", help="folder hasil poll_bmkg.py")
    r.add_argument("--landing-dir", default="data_raw", help="folder simpan salinan respons API")
    r.add_argument("--days", type=int, default=7, help="run PERTAMA: ambil N hari ke belakang (default 7)")
    r.add_argument("--start", help="paksa tanggal mulai YYYY-MM-DD (abaikan watermark)")
    r.add_argument("--end", help="tanggal akhir YYYY-MM-DD (default: sekarang)")
    r.add_argument("--lookback-days", type=int, default=3,
                   help="run berikutnya: mundur N hari dari watermark untuk menangkap revisi (default 3)")
    r.add_argument("--minmag", type=float, default=4.5,
                   help="magnitudo minimum yang ditarik (default 4.5; perbandingan M>=5 dilakukan di tahap mart)")
    for s in ("usgs", "emsc", "gfz"):
        r.add_argument(f"--{s}-url", help=f"ganti URL dasar {s} (untuk uji)")
    args = ap.parse_args()

    try:
        conn = connect()
    except Exception as e:
        sys.exit(f"Tidak bisa terhubung ke database: {e}\nPeriksa file .env dan pastikan PostgreSQL berjalan.")
    try:
        {"init": cmd_init, "run": cmd_run, "report": cmd_report}[args.cmd](conn, args)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
