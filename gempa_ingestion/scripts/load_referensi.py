#!/usr/bin/env python3
"""
load_referensi.py - Ingestion DATA REFERENSI ke lapisan raw (scope B dan C).

Sama seperti ingest.py: Python hanya mengambil data dan menyimpannya APA ADANYA
ke skema raw (append, record_hash mencegah dobel), lalu mencatat run di
ops.run_manifest. Pembersihan dan pengolahan spasial dikerjakan Hop + SQL.

  ref_wilayah_adm1 : batas provinsi        geoBoundaries gbOpen IDN ADM1 (CC BY 4.0)
  ref_wilayah_adm2 : batas kabupaten/kota  geoBoundaries gbOpen IDN ADM2 (CC BY 4.0)
  ref_sesar        : sesar aktif           GEM Global Active Faults (CC BY-SA 4.0)
  ref_penduduk     : penduduk per provinsi BPS, dari referensi/penduduk_provinsi.csv

Syarat: sql/20_postgis_referensi.sql sudah dijalankan (tabel raw.ref_* ada).

Contoh (jalankan dari folder gempa_ingestion):
  python scripts\\load_referensi.py               # semua
  python scripts\\load_referensi.py penduduk      # hanya penduduk (setelah CSV diisi)
"""

import argparse
import csv
import json
import sys
import uuid
from pathlib import Path

# pakai ulang fungsi dari ingest.py (koneksi, .env, fetch, hash, manifest)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingestion"))
import ingest as ing                                   # noqa: E402
from psycopg2.extras import Json, execute_values       # noqa: E402

GB = "https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/main/releaseData/gbOpen/IDN"
URLS = {
    "ADM1": f"{GB}/ADM1/geoBoundaries-IDN-ADM1_simplified.geojson",
    "ADM2": f"{GB}/ADM2/geoBoundaries-IDN-ADM2_simplified.geojson",
    "sesar": "https://raw.githubusercontent.com/GEMScienceTools/gem-global-active-faults/"
             "master/geojson/gem_active_faults_harmonized.geojson",
}
# kotak studi diperlebar 1 derajat supaya sesar di tepi kotak ikut terbawa
KOTAK = {"lat_min": -12, "lat_max": 7, "lon_min": 93, "lon_max": 143}
CSV_PENDUDUK = ROOT / "referensi" / "penduduk_provinsi.csv"
PILIHAN = ["wilayah", "sesar", "penduduk"]


def dumps(o):
    return json.dumps(o, ensure_ascii=False)


def simpan_landing(nama, body):
    folder = ROOT / "data_raw" / "referensi"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{nama}_{ing.utcnow().strftime('%Y%m%dT%H%M%SZ')}.geojson").write_bytes(body)


def selesai(conn, cur, run_id, source, fetched, inserted, pesan=None):
    dup = fetched - inserted
    ok = ing.reconcile(fetched, inserted, dup, None)
    ing.manifest_finish(cur, run_id, source, "success", fetched, inserted, dup, None, ok, pesan)
    conn.commit()
    ing.log(f"{source:<17}: {fetched} record, {inserted} masuk, {dup} duplikat, "
            f"rekonsiliasi={'OK' if ok else 'GAGAL'}" + (f"  ({pesan})" if pesan else ""))
    return True


def muat_wilayah(conn, run_id, level):
    source = f"ref_wilayah_{level.lower()}"
    url = URLS[level]
    ing.manifest_start(conn, run_id, source, url)
    try:
        body = ing.fetch(url, timeout=180)
        simpan_landing(f"geoboundaries_IDN_{level}", body)
        fitur = json.loads(body.decode("utf-8"))["features"]
        rows = [(run_id, level, url, f["properties"].get("shapeID"), ing.canonical_hash(f), Json(f, dumps=dumps))
                for f in fitur]
        with conn.cursor() as cur:
            inserted = ing.insert_rows(
                cur,
                "INSERT INTO raw.ref_batas_wilayah (run_id, level, source_url, record_key, record_hash, payload) "
                "VALUES %s ON CONFLICT (level, record_hash) DO NOTHING RETURNING 1", rows)
            return selesai(conn, cur, run_id, source, len(rows), inserted)
    except Exception as e:
        return ing.fail(conn, run_id, source, e)


def menyentuh_kotak(geom):
    if geom["type"] == "LineString":
        titik = geom["coordinates"]
    elif geom["type"] == "MultiLineString":
        titik = [p for garis in geom["coordinates"] for p in garis]
    else:
        return False
    return any(KOTAK["lat_min"] <= p[1] <= KOTAK["lat_max"] and KOTAK["lon_min"] <= p[0] <= KOTAK["lon_max"]
               for p in titik)


def muat_sesar(conn, run_id):
    source = "ref_sesar"
    url = URLS["sesar"]
    ing.manifest_start(conn, run_id, source, url)
    try:
        body = ing.fetch(url, timeout=180)
        simpan_landing("gem_active_faults", body)
        semua = json.loads(body.decode("utf-8"))["features"]
        fitur = [f for f in semua if f.get("geometry") and menyentuh_kotak(f["geometry"])]
        rows = [(run_id, url, f["properties"].get("catalog_id"), ing.canonical_hash(f), Json(f, dumps=dumps))
                for f in fitur]
        with conn.cursor() as cur:
            inserted = ing.insert_rows(
                cur,
                "INSERT INTO raw.ref_sesar (run_id, source_url, record_key, record_hash, payload) "
                "VALUES %s ON CONFLICT (record_hash) DO NOTHING RETURNING 1", rows)
            return selesai(conn, cur, run_id, source, len(rows), inserted,
                           f"{len(fitur)} dari {len(semua)} sesar global menyentuh kotak studi")
    except Exception as e:
        return ing.fail(conn, run_id, source, e)


def muat_penduduk(conn, run_id):
    source = "ref_penduduk"
    ing.manifest_start(conn, run_id, source, str(CSV_PENDUDUK))
    try:
        if not CSV_PENDUDUK.exists():
            raise FileNotFoundError(f"file tidak ada: {CSV_PENDUDUK}")
        with CSV_PENDUDUK.open(encoding="utf-8-sig", newline="") as fh:
            baris = list(csv.DictReader(fh))
        terisi = []
        for b in baris:
            nilai = (b.get("penduduk_ribu") or "").strip().replace(",", ".")
            if not nilai:
                continue
            terisi.append({"provinsi": b["provinsi"].strip(), "tahun": b.get("tahun", "").strip(),
                           "penduduk_ribu": nilai, "sumber": (b.get("sumber") or "").strip()})
        rows = [(run_id, CSV_PENDUDUK.name, f"{r['provinsi']}|{r['tahun']}", ing.canonical_hash(r), Json(r, dumps=dumps))
                for r in terisi]
        with conn.cursor() as cur:
            inserted = ing.insert_rows(
                cur,
                "INSERT INTO raw.ref_penduduk (run_id, source_file, record_key, record_hash, payload) "
                "VALUES %s ON CONFLICT (record_hash) DO NOTHING RETURNING 1", rows)
            pesan = None
            if len(terisi) < len(baris):
                pesan = f"PERINGATAN: {len(baris) - len(terisi)} provinsi belum diisi di CSV"
            return selesai(conn, cur, run_id, source, len(rows), inserted, pesan)
    except Exception as e:
        return ing.fail(conn, run_id, source, e)


def main():
    ing.load_dotenv()
    ap = argparse.ArgumentParser(description="Muat data referensi (wilayah, sesar, penduduk) ke skema raw.")
    ap.add_argument("bagian", nargs="*", metavar="bagian", help="wilayah sesar penduduk (kosong = semua)")
    args = ap.parse_args()
    bagian = args.bagian or PILIHAN
    salah = [b for b in bagian if b not in PILIHAN]
    if salah:
        sys.exit(f"bagian tidak dikenal: {salah}. Pilihan: {PILIHAN}")

    try:
        conn = ing.connect()
    except Exception as e:
        sys.exit(f"Tidak bisa terhubung ke database: {e}")
    run_id = uuid.uuid4().hex[:12]
    ing.log(f"run referensi {run_id} -> {', '.join(bagian)}")
    hasil = []
    try:
        if "wilayah" in bagian:
            hasil += [muat_wilayah(conn, run_id, "ADM1"), muat_wilayah(conn, run_id, "ADM2")]
        if "sesar" in bagian:
            hasil.append(muat_sesar(conn, run_id))
        if "penduduk" in bagian:
            hasil.append(muat_penduduk(conn, run_id))
    finally:
        conn.close()
    if not all(hasil):
        ing.log("Selesai dengan kegagalan (lihat ops.run_manifest).")
        sys.exit(1)
    ing.log("Selesai.")


if __name__ == "__main__":
    main()
