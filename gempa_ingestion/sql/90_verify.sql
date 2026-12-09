-- =====================================================================
-- 90_verify.sql  -  Pemeriksaan hasil ingestion (jalankan di DBeaver / psql)
-- =====================================================================

-- 1) Riwayat run (bukti pipeline berjalan) + rekonsiliasi
SELECT run_id, source, status, rows_fetched, rows_inserted, rows_duplicate,
       reconciled, api_count, started_at, finished_at, error
FROM ops.run_manifest
ORDER BY started_at DESC, source
LIMIT 40;

-- 2) Jumlah baris di tiap tabel raw
SELECT 'bmkg_event' AS tabel, count(*) FROM raw.bmkg_event
UNION ALL SELECT 'usgs_event', count(*) FROM raw.usgs_event
UNION ALL SELECT 'emsc_event', count(*) FROM raw.emsc_event
UNION ALL SELECT 'gfz_event',  count(*) FROM raw.gfz_event;

-- 3) BMKG per endpoint
SELECT endpoint, count(*) FROM raw.bmkg_event GROUP BY endpoint ORDER BY endpoint;

-- 4) Contoh isi payload (JSONB) tiap sumber
SELECT payload->>'Magnitude' AS mag, payload->>'DateTime' AS waktu_utc, payload->>'Wilayah' AS wilayah
FROM raw.bmkg_event WHERE endpoint = 'gempaterkini' ORDER BY raw_id DESC LIMIT 5;

SELECT record_key, payload->'properties'->>'mag' AS mag, payload->'properties'->>'place' AS tempat
FROM raw.usgs_event ORDER BY raw_id DESC LIMIT 5;

SELECT record_key, payload->'properties'->>'mag' AS mag, payload->'properties'->>'flynn_region' AS wilayah
FROM raw.emsc_event ORDER BY raw_id DESC LIMIT 5;

SELECT record_key, payload->>'Magnitude' AS mag, payload->>'EventLocationName' AS wilayah
FROM raw.gfz_event ORDER BY raw_id DESC LIMIT 5;

-- 5) Watermark tiap sumber
SELECT * FROM ops.watermark ORDER BY source;

-- 6) Cek idempoten: jalankan ingestion dua kali, rows_inserted run kedua harus 0
--    (kecuali sumber memang punya data baru / revisi)
