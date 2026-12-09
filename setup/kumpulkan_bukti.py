"""
kumpulkan_bukti.py - Menjalankan uji penerimaan dan mengumpulkan bukti untuk laporan UAS (Kelompok A04).

Urutan (semua tercatat di setup/bukti/):
  1. Snapshot awal jumlah baris tiap lapisan.
  2. Keamanan: terapkan sql/40_keamanan.sql, lalu uji otorisasi positif dan negatif (SET ROLE).
  3. Uji negatif DQ (baris rusak di dalam transaksi, lalu ROLLBACK).
  4. Kegagalan terkontrol: ingestion USGS ke URL salah -> status failed di ops.run_manifest.
  5. Pemulihan: jalankan wf_ingestion (Hop) -> USGS diambil ulang dari watermark.
  6. Uji idempoten: jalankan wf_ingestion sekali lagi, bandingkan jumlah baris.
  7. Kumpulkan KPI, DQ, rekonsiliasi, SLI, profil data, kamus data, ukuran tabel.
Hasil: setup/bukti/bukti.json dan log tiap langkah.
"""
import datetime as dt
import decimal
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.environ["USERPROFILE"])
BASE = HOME / "Desktop" / "gempa_uas"
ING = BASE / "gempa_ingestion"
PRJ = BASE / "project_UAS_A04_DatEng"
HOP = HOME / "Desktop" / "apache-hop-client-2.19.0" / "hop"
OUT = BASE / "setup" / "bukti"
OUT.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(ING / "ingestion"))
import ingest as ing  # noqa: E402
import psycopg2  # noqa: E402
from psycopg2.extras import RealDictCursor  # noqa: E402

os.chdir(ING)
ing.load_dotenv()
B = {"dibuat_wib": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "langkah": {}}


def log(m):
    print(f"[{dt.datetime.now():%H:%M:%S}] {m}", flush=True)


def conn():
    c = ing.connect()
    c.autocommit = True
    return c


def q(c, sql, params=None):
    with c.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()] if cur.description else []


def aman(c, nama, sql):
    try:
        B[nama] = q(c, sql)
    except Exception as e:
        B[nama] = {"error": str(e).splitlines()[0]}
        log(f"{nama}: {B[nama]}")


def jalankan(nama, cmd, cwd):
    log(f"[{nama}] $ {' '.join(map(str, cmd))}")
    t0 = time.time()
    p = subprocess.run([str(x) for x in cmd], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, encoding="utf-8", errors="replace")
    durasi = round(time.time() - t0, 1)
    (OUT / f"log_{nama}.txt").write_text(p.stdout, encoding="utf-8")
    B["langkah"][nama] = {"perintah": " ".join(map(str, cmd)), "kode_keluar": p.returncode,
                          "durasi_detik": durasi, "mulai_wib": dt.datetime.fromtimestamp(t0).strftime("%Y-%m-%d %H:%M:%S"),
                          "jumlah_baris_error_log": sum(1 for l in p.stdout.splitlines()
                                                        if " - ERROR" in l or "Exception" in l)}
    log(f"[{nama}] kode keluar {p.returncode}, {durasi} detik")
    return p.returncode


SNAP = """
SELECT 'raw.bmkg_event' AS lapisan, count(*) AS n FROM raw.bmkg_event
UNION ALL SELECT 'raw.usgs_event', count(*) FROM raw.usgs_event
UNION ALL SELECT 'raw.emsc_event', count(*) FROM raw.emsc_event
UNION ALL SELECT 'raw.gfz_event', count(*) FROM raw.gfz_event
UNION ALL SELECT 'stg.event_all', count(*) FROM stg.event_all
UNION ALL SELECT 'dq.event_clean', count(*) FROM dq.event_clean
UNION ALL SELECT 'dq.quarantine', count(*) FROM dq.quarantine
UNION ALL SELECT 'dim.dim_sumber', count(*) FROM dim.dim_sumber
UNION ALL SELECT 'dim.dim_waktu', count(*) FROM dim.dim_waktu
UNION ALL SELECT 'dim.dim_wilayah', count(*) FROM dim.dim_wilayah
UNION ALL SELECT 'dim.dim_wilayah_admin', count(*) FROM dim.dim_wilayah_admin
UNION ALL SELECT 'mart.fact_gempa', count(*) FROM mart.fact_gempa
UNION ALL SELECT 'mart.fact_pasangan_kejadian', count(*) FROM mart.fact_pasangan_kejadian
UNION ALL SELECT 'mart.fact_gempa_lokasi', count(*) FROM mart.fact_gempa_lokasi
UNION ALL SELECT 'stg.batas_wilayah', count(*) FROM stg.batas_wilayah
UNION ALL SELECT 'stg.sesar', count(*) FROM stg.sesar
"""


def uji_keamanan(c):
    sql = (ING / "sql" / "40_keamanan.sql").read_text(encoding="utf-8")
    with c.cursor() as cur:
        cur.execute(sql)
    uji = [
        ("A1 baca view konsumen mart.v_kpi_ringkasan", "SELECT count(*) FROM mart.v_kpi_ringkasan", "DIIZINKAN"),
        ("A2 baca view peta mart.v_peta_gempa", "SELECT count(*) FROM mart.v_peta_gempa", "DIIZINKAN"),
        ("A3 baca tabel raw.usgs_event", "SELECT count(*) FROM raw.usgs_event", "DITOLAK"),
        ("A4 baca tabel ops.run_manifest", "SELECT count(*) FROM ops.run_manifest", "DITOLAK"),
        ("A5 baca tabel fakta langsung mart.fact_gempa", "SELECT count(*) FROM mart.fact_gempa", "DITOLAK"),
        ("A6 ubah data mart.fact_gempa", "DELETE FROM mart.fact_gempa WHERE false", "DITOLAK"),
        ("A7 tulis ke raw.bmkg_event", "INSERT INTO raw.bmkg_event (run_id, endpoint, source_file, record_hash, payload) "
                                       "VALUES ('x','x','x','x','{}')", "DITOLAK"),
    ]
    hasil = []
    for nama, s, harapan in uji:
        c.autocommit = False
        cur = c.cursor()
        try:
            cur.execute("SET LOCAL ROLE gempa_pembaca")
            cur.execute(s)
            observasi, pesan = "DIIZINKAN", ""
        except Exception as e:
            observasi, pesan = "DITOLAK", str(e).splitlines()[0]
        c.rollback()
        c.autocommit = True
        hasil.append({"uji": nama, "sql": s, "harapan": harapan, "observasi": observasi,
                      "status": "LULUS" if observasi == harapan else "GAGAL", "pesan": pesan})
    B["uji_keamanan"] = hasil
    B["hak_akses_peran"] = q(c, """
        SELECT table_schema, table_name, privilege_type FROM information_schema.role_table_grants
        WHERE grantee = 'gempa_pembaca' ORDER BY 1, 2""")
    log("keamanan: " + ", ".join(f"{h['uji'][:2]}={h['status']}" for h in hasil))


def uji_negatif_dq(c):
    c.autocommit = False
    cur = c.cursor(cursor_factory=RealDictCursor)
    hasil = []
    kasus = [
        ("N1 magnitudo 15 dan di luar kotak studi", 40.0, 10.0, 10, 15.0, "mw", "now() - interval '1 hour'", "DQ03, DQ06"),
        ("N2 waktu 2 hari di masa depan", -6.0, 106.0, 10, 5.0, "mw", "now() + interval '2 day'", "DQ02"),
        ("N3 kedalaman 900 km", -6.0, 106.0, 900, 5.0, "mw", "now() - interval '1 hour'", "DQ05"),
        ("N4 jenis magnitudo kosong (peringatan saja)", -6.0, 106.0, 10, 5.0, None, "now() - interval '1 hour'", "WARN DQ09"),
    ]
    try:
        for i, (nama, lat, lon, dep, mag, mt, waktu, harapan) in enumerate(kasus, 1):
            cur.execute(f"""
                INSERT INTO stg.event_all (event_key, source, source_order, event_id, event_time_utc,
                    latitude, longitude, depth_km, magnitude, mag_type, region_text, detail_sumber,
                    n_versi, raw_id, run_id, record_hash)
                VALUES (%s, 'USGS', 2, %s, {waktu}, %s, %s, %s, %s, %s, 'baris uji negatif', 'uji', 1, -1, 'uji', 'uji')""",
                        (f"UJI:NEGATIF-{i}", f"NEGATIF-{i}", lat, lon, dep, mag, mt))
            cur.execute("SELECT event_key, dq_error_codes, dq_warn_codes FROM dq.v_event_checked WHERE event_key = %s",
                        (f"UJI:NEGATIF-{i}",))
            r = dict(cur.fetchone())
            r.update({"kasus": nama, "harapan": harapan})
            hasil.append(r)
    finally:
        c.rollback()
        c.autocommit = True
    B["uji_negatif_dq"] = hasil
    B["uji_negatif_sisa_setelah_rollback"] = q(c, "SELECT count(*) AS n FROM stg.event_all WHERE event_key LIKE 'UJI:%'")
    log(f"uji negatif DQ: {[(h['kasus'][:2], h['dq_error_codes'], h['dq_warn_codes']) for h in hasil]}")


def kumpulkan(c):
    aman(c, "rekonsiliasi", "SELECT * FROM ops.v_rekonsiliasi_lapisan")
    aman(c, "kpi_ringkasan", "SELECT * FROM mart.v_kpi_ringkasan")
    aman(c, "kpi_selisih_pasangan", "SELECT * FROM mart.v_kpi_q1_selisih_pasangan ORDER BY pasangan_lembaga")
    aman(c, "kpi_cakupan", "SELECT * FROM mart.v_kpi_q2_cakupan ORDER BY lembaga")
    aman(c, "kpi_m5_bulanan", "SELECT * FROM mart.v_kpi_q1_m5_per_bulan ORDER BY tahun_bulan")
    aman(c, "kpi_bulanan", "SELECT * FROM mart.v_kpi_bulanan ORDER BY tahun_bulan, lembaga")
    aman(c, "kpi_provinsi", "SELECT * FROM mart.v_kpi_provinsi ORDER BY 2 DESC NULLS LAST")
    aman(c, "kpi_sesar", "SELECT * FROM mart.v_kpi_sesar")
    aman(c, "kpi_inkonsistensi_zona", "SELECT * FROM mart.v_kpi_q3_inkonsistensi_wilayah ORDER BY rata_jarak_km DESC LIMIT 10")
    aman(c, "sebaran_n_lembaga", """SELECT n_lembaga_mencatat, count(*) AS catatan,
        round(count(*) * 1.0 / n_lembaga_mencatat, 1) AS perkiraan_gempa FROM mart.fact_gempa GROUP BY 1 ORDER BY 1""")
    aman(c, "sebaran_n_lembaga_m5", """SELECT n_lembaga_mencatat, count(*) AS catatan FROM mart.fact_gempa
        WHERE is_m5_plus = 1 GROUP BY 1 ORDER BY 1""")
    # rekonsiliasi KPI terhadap tabel fakta
    aman(c, "rekonsiliasi_kpi", """
        SELECT 'K1 jumlah pasangan di KPI selisih = fact_pasangan_kejadian' AS cek,
               (SELECT sum(jumlah_pasangan) FROM mart.v_kpi_q1_selisih_pasangan) AS kiri,
               (SELECT count(*) FROM mart.fact_pasangan_kejadian) AS kanan
        UNION ALL
        SELECT 'K2 jumlah catatan di ringkasan = fact_gempa',
               (SELECT jumlah_catatan FROM mart.v_kpi_ringkasan), (SELECT count(*) FROM mart.fact_gempa)
        UNION ALL
        SELECT 'K3 total catatan bulanan = fact_gempa',
               (SELECT sum(jumlah_gempa) FROM mart.v_kpi_bulanan), (SELECT count(*) FROM mart.fact_gempa)
        UNION ALL
        SELECT 'K4 catatan M>=5 bulanan (4 lembaga) = fact_gempa is_m5_plus',
               (SELECT sum(catatan_bmkg + catatan_usgs + catatan_emsc + catatan_gfz) FROM mart.v_kpi_q1_m5_per_bulan),
               (SELECT count(*) FROM mart.fact_gempa WHERE is_m5_plus = 1)
        UNION ALL
        SELECT 'K5 jumlah pasangan langsung = sum(n_lembaga_mencatat-1)/2',
               (SELECT count(*) FROM mart.fact_pasangan_kejadian),
               (SELECT sum(n_lembaga_mencatat - 1) / 2 FROM mart.fact_gempa)""")
    aman(c, "uji_peta", """SELECT count(*) AS jumlah_titik, count(*) FILTER (WHERE label_popup IS NULL) AS tanpa_popup,
        count(*) FILTER (WHERE provinsi IS NULL) AS tanpa_provinsi,
        count(*) FILTER (WHERE status_lokasi = 'Darat') AS di_darat,
        count(*) FILTER (WHERE status_lokasi <> 'Darat') AS di_luar_daratan FROM mart.v_peta_gempa""")
    aman(c, "uji_pencocokan", """SELECT count(*) FILTER (WHERE selisih_detik_abs > 60) AS lewat_60_detik,
        count(*) FILTER (WHERE jarak_km > 100) AS lewat_100_km,
        (SELECT count(*) FROM (SELECT event_key_a, sumber_b FROM mart.fact_pasangan_kejadian GROUP BY 1, 2
          HAVING count(*) > 1) d) AS dipasangkan_ganda,
        round(max(selisih_detik_abs), 1) AS maks_selisih_detik, round(max(jarak_km), 1) AS maks_jarak_km,
        round(percentile_cont(0.5) WITHIN GROUP (ORDER BY selisih_detik_abs)::numeric, 2) AS median_detik,
        round(percentile_cont(0.95) WITHIN GROUP (ORDER BY selisih_detik_abs)::numeric, 2) AS p95_detik,
        round(percentile_cont(0.5) WITHIN GROUP (ORDER BY jarak_km)::numeric, 1) AS median_km,
        round(percentile_cont(0.95) WITHIN GROUP (ORDER BY jarak_km)::numeric, 1) AS p95_km
        FROM mart.fact_pasangan_kejadian""")
    # sensitivitas ambang (dihitung ulang dari dq.event_clean, tanpa mengubah tabel)
    aman(c, "sensitivitas_ambang", """
        WITH e AS (SELECT * FROM dq.event_clean),
        k AS (SELECT a.event_key ka, b.event_key kb, a.source sa, b.source sb,
                     abs(extract(epoch FROM b.event_time_utc - a.event_time_utc)) dt,
                     util.jarak_km(a.latitude, a.longitude, b.latitude, b.longitude) km
              FROM e a JOIN e b ON a.source_order < b.source_order
               AND b.event_time_utc BETWEEN a.event_time_utc - interval '180 second' AND a.event_time_utc + interval '180 second'),
        g AS (SELECT d, j FROM (VALUES (30),(60),(120)) x(d) CROSS JOIN (VALUES (50),(100),(150)) y(j)),
        lolos AS (SELECT g.d, g.j, k.*, row_number() OVER (PARTITION BY g.d, g.j, k.ka, k.sb ORDER BY k.dt, k.km, k.kb) ra,
                         row_number() OVER (PARTITION BY g.d, g.j, k.kb, k.sa ORDER BY k.dt, k.km, k.ka) rb
                  FROM g JOIN k ON k.dt <= g.d AND k.km <= g.j)
        SELECT d AS ambang_detik, j AS ambang_km, count(*) FILTER (WHERE ra = 1 AND rb = 1) AS jumlah_pasangan
        FROM lolos GROUP BY d, j ORDER BY d, j""")
    aman(c, "dq_rule", "SELECT * FROM dq.rule ORDER BY rule_code")
    aman(c, "dq_scorecard_terakhir", "SELECT * FROM dq.v_scorecard_terakhir ORDER BY source, rule_code")
    aman(c, "dq_scorecard_riwayat", """SELECT run_ts, count(*) AS baris, sum(n_gagal) AS total_gagal
        FROM dq.scorecard GROUP BY run_ts ORDER BY run_ts DESC LIMIT 15""")
    aman(c, "dq_warn_sebaran", """SELECT source, dq_warn_codes, count(*) AS n FROM dq.event_clean
        WHERE dq_warn_codes IS NOT NULL AND dq_warn_codes <> '' GROUP BY 1, 2 ORDER BY 1, 2""")
    aman(c, "karantina", "SELECT * FROM dq.quarantine LIMIT 20")
    aman(c, "run_manifest", """SELECT run_id, source, status, started_at AT TIME ZONE 'Asia/Jakarta' AS mulai_wib,
        round(extract(epoch FROM finished_at - started_at)::numeric, 1) AS durasi_detik,
        window_start, window_end, api_count, rows_fetched, rows_inserted, rows_duplicate, reconciled,
        left(error, 160) AS error FROM ops.run_manifest ORDER BY started_at DESC, source LIMIT 60""")
    aman(c, "run_manifest_ringkas", """SELECT source, status, count(*) AS jumlah_run, sum(rows_fetched) AS fetched,
        sum(rows_inserted) AS inserted, sum(rows_duplicate) AS duplicate,
        round(avg(extract(epoch FROM finished_at - started_at))::numeric, 1) AS rata_durasi_detik,
        min(started_at AT TIME ZONE 'Asia/Jakarta') AS run_pertama, max(started_at AT TIME ZONE 'Asia/Jakarta') AS run_terakhir
        FROM ops.run_manifest GROUP BY 1, 2 ORDER BY 1, 2""")
    aman(c, "watermark", "SELECT source, last_event_time, updated_at, run_id FROM ops.watermark ORDER BY source")
    aman(c, "sli_kesegaran", "SELECT * FROM ops.v_sli_kesegaran ORDER BY source")
    aman(c, "sli_keberhasilan", "SELECT * FROM ops.v_sli_keberhasilan ORDER BY source")
    aman(c, "bmkg_per_endpoint", "SELECT endpoint, count(*) AS n FROM raw.bmkg_event GROUP BY 1 ORDER BY 1")
    aman(c, "file_bmkg", """SELECT split_part(file_name, '/', 1) AS endpoint, count(*) AS file, sum(record_count) AS record
        FROM ops.ingested_file GROUP BY 1 ORDER BY 1""")
    aman(c, "referensi_raw", """SELECT 'raw.ref_batas_wilayah' AS t, count(*) n FROM raw.ref_batas_wilayah
        UNION ALL SELECT 'raw.ref_sesar', count(*) FROM raw.ref_sesar
        UNION ALL SELECT 'raw.ref_penduduk', count(*) FROM raw.ref_penduduk""")
    aman(c, "batas_per_level", "SELECT level, count(*) AS n FROM stg.batas_wilayah GROUP BY 1 ORDER BY 1")
    aman(c, "profil_sumber", """SELECT source, count(*) AS n, count(DISTINCT event_id) AS id_unik,
        min(event_time_utc) AS waktu_awal, max(event_time_utc) AS waktu_akhir,
        min(magnitude) AS mag_min, round(avg(magnitude), 2) AS mag_rata, max(magnitude) AS mag_maks,
        count(*) FILTER (WHERE mag_type IS NULL) AS mag_type_kosong,
        count(*) FILTER (WHERE depth_km IS NULL) AS kedalaman_kosong,
        round(avg(depth_km), 1) AS kedalaman_rata, max(n_versi) AS versi_maks,
        count(*) FILTER (WHERE n_versi > 1) AS kejadian_berrevisi
        FROM stg.event_all GROUP BY source ORDER BY source""")
    aman(c, "lokasi_ringkas", """SELECT status_lokasi, count(*) AS n, round(avg(jarak_sesar_km), 1) AS rata_jarak_sesar_km
        FROM mart.fact_gempa_lokasi GROUP BY 1""")
    aman(c, "kamus_data", """SELECT c.table_schema, c.table_name, t.table_type, c.ordinal_position, c.column_name, c.data_type
        FROM information_schema.columns c JOIN information_schema.tables t
          ON t.table_schema = c.table_schema AND t.table_name = c.table_name
        WHERE c.table_schema IN ('raw','stg','dq','dim','mart','ops','util')
        ORDER BY 1, 2, 4""")
    aman(c, "objek_per_skema", """SELECT table_schema, table_type, count(*) AS n FROM information_schema.tables
        WHERE table_schema IN ('raw','stg','dq','dim','mart','ops') GROUP BY 1, 2 ORDER BY 1, 2""")
    aman(c, "ukuran", """SELECT pg_size_pretty(pg_database_size(current_database())) AS ukuran_db,
        (SELECT version()) AS versi_postgres,
        (SELECT extversion FROM pg_extension WHERE extname = 'postgis') AS versi_postgis""")
    aman(c, "ukuran_tabel", """SELECT schemaname || '.' || relname AS tabel, n_live_tup AS baris_perkiraan,
        pg_size_pretty(pg_total_relation_size(relid)) AS ukuran
        FROM pg_stat_user_tables ORDER BY pg_total_relation_size(relid) DESC LIMIT 15""")
    aman(c, "contoh_pasangan", """SELECT p.pasangan_lembaga, p.waktu_a AT TIME ZONE 'Asia/Jakarta' AS waktu_wib,
        p.magnitude_a, p.magnitude_b, p.selisih_detik, p.jarak_km, p.kedalaman_a, p.kedalaman_b, l.kabupaten, l.provinsi
        FROM mart.fact_pasangan_kejadian p LEFT JOIN mart.fact_gempa_lokasi l ON l.event_key = p.event_key_a
        ORDER BY greatest(p.magnitude_a, p.magnitude_b) DESC LIMIT 8""")
    aman(c, "gempa_terbesar", """SELECT lembaga, waktu_wib, magnitude, mag_type, depth_km, kabupaten, provinsi,
        status_lokasi, n_lembaga_mencatat FROM mart.v_peta_gempa ORDER BY magnitude DESC LIMIT 8""")


def main():
    c = conn()
    log("1. snapshot awal")
    B["snapshot_awal"] = q(c, SNAP)
    log("2. uji keamanan")
    uji_keamanan(c)
    log("3. uji negatif DQ")
    uji_negatif_dq(c)

    py = sys.executable
    log("4. kegagalan terkontrol: ingestion USGS ke URL yang salah")
    B["watermark_sebelum_gagal"] = q(c, "SELECT source, last_event_time FROM ops.watermark WHERE source = 'usgs'")
    k = jalankan("4_gagal_terkontrol", [py, "ingestion/ingest.py", "run", "usgs",
                                        "--usgs-url", "https://earthquake.usgs.gov/fdsnws/event/1/query_SALAH"], ING)
    B["run_gagal"] = q(c, """SELECT run_id, source, status, started_at AT TIME ZONE 'Asia/Jakarta' AS mulai_wib,
        rows_fetched, rows_inserted, left(error, 200) AS error FROM ops.run_manifest
        WHERE source = 'usgs' ORDER BY started_at DESC LIMIT 1""")
    B["watermark_setelah_gagal"] = q(c, "SELECT source, last_event_time FROM ops.watermark WHERE source = 'usgs'")
    B["raw_usgs_setelah_gagal"] = q(c, "SELECT count(*) AS n FROM raw.usgs_event")
    log(f"   status run gagal: {B['run_gagal']}")

    wf = PRJ / "workflow" / "wf_ingestion.hwf"
    hop = ["cmd", "/c", HOP / "hop-run.bat", "-j", "project_UAS_A04_DatEng", "-r", "local", "-f", wf, "-l", "Basic"]
    log("5. pemulihan: wf_ingestion run 1 (Hop)")
    jalankan("5_pemulihan_wf_run1", hop, HOP)
    B["run_pulih"] = q(c, """SELECT run_id, source, status, started_at AT TIME ZONE 'Asia/Jakarta' AS mulai_wib,
        window_start, rows_fetched, rows_inserted, rows_duplicate, reconciled FROM ops.run_manifest
        WHERE source = 'usgs' ORDER BY started_at DESC LIMIT 1""")
    B["snapshot_setelah_run1"] = q(c, SNAP)

    log("6. idempoten: wf_ingestion run 2 (Hop)")
    jalankan("6_idempoten_wf_run2", hop, HOP)
    B["snapshot_setelah_run2"] = q(c, SNAP)
    B["run2_manifest"] = q(c, """SELECT source, status, rows_fetched, rows_inserted, rows_duplicate, reconciled
        FROM ops.run_manifest WHERE run_id = (SELECT run_id FROM ops.run_manifest
        WHERE source IN ('usgs','emsc','gfz','bmkg') ORDER BY started_at DESC LIMIT 1) ORDER BY source""")

    log("7. kumpulkan KPI, DQ, operasi, metadata")
    kumpulkan(c)
    (OUT / "bukti.json").write_text(json.dumps(B, ensure_ascii=False, indent=1, default=lambda o: float(o)
                                               if isinstance(o, decimal.Decimal) else str(o)), encoding="utf-8")
    log(f"SELESAI. Bukti tersimpan di {OUT / 'bukti.json'}")
    gagal = [h for h in B["uji_keamanan"] if h["status"] != "LULUS"]
    rek = [r for r in B.get("rekonsiliasi", []) if isinstance(r, dict) and r.get("hasil") != "LULUS"]
    log(f"ringkas: keamanan gagal={len(gagal)}, rekonsiliasi gagal={len(rek)}, "
        f"wf run1 kode={B['langkah']['5_pemulihan_wf_run1']['kode_keluar']}, "
        f"wf run2 kode={B['langkah']['6_idempoten_wf_run2']['kode_keluar']}")


if __name__ == "__main__":
    main()
