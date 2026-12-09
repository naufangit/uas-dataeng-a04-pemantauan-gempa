-- =====================================================================
-- 90_uji_dan_bukti.sql  -  Uji penerimaan dan query bukti untuk laporan
-- JANGAN dijalankan sekaligus. Jalankan per bagian (blok sorot, Ctrl+Enter
-- untuk satu query, Alt+X untuk satu blok). Simpan tangkapan layar hasilnya.
-- =====================================================================


-- =====================================================================
-- UJI-1  Rekonsiliasi antar-lapisan
-- Harapan: semua baris hasil = LULUS
-- =====================================================================
SELECT * FROM ops.v_rekonsiliasi_lapisan;


-- =====================================================================
-- UJI-2  Idempoten: menjalankan workflow dua kali tidak menggandakan data
-- Langkah: (a) jalankan blok SNAPSHOT dengan label 'sebelum',
--          (b) jalankan wf_ingestion di Hop sekali lagi,
--          (c) jalankan blok SNAPSHOT dengan label 'sesudah',
--          (d) jalankan query PERBANDINGAN.
-- Harapan: kolom selisih = 0 untuk semua lapisan setelah raw.
--          (raw boleh bertambah HANYA jika memang ada gempa baru/revisi.)
-- =====================================================================
CREATE TABLE IF NOT EXISTS ops.uji_idempoten (
    label      text,
    lapisan    text,
    jumlah     bigint,
    diambil_at timestamptz DEFAULT now()
);

-- SNAPSHOT (ganti 'sebelum' menjadi 'sesudah' pada pengambilan kedua)
DELETE FROM ops.uji_idempoten WHERE label = 'sebelum';
INSERT INTO ops.uji_idempoten (label, lapisan, jumlah)
SELECT 'sebelum', t, n FROM (
    SELECT 'raw (4 sumber)' AS t,
           (SELECT count(*) FROM raw.bmkg_event) + (SELECT count(*) FROM raw.usgs_event)
         + (SELECT count(*) FROM raw.emsc_event) + (SELECT count(*) FROM raw.gfz_event) AS n
    UNION ALL SELECT 'stg.event_all',              (SELECT count(*) FROM stg.event_all)
    UNION ALL SELECT 'dq.event_clean',             (SELECT count(*) FROM dq.event_clean)
    UNION ALL SELECT 'dq.quarantine',              (SELECT count(*) FROM dq.quarantine)
    UNION ALL SELECT 'mart.fact_gempa',            (SELECT count(*) FROM mart.fact_gempa)
    UNION ALL SELECT 'mart.fact_pasangan_kejadian',(SELECT count(*) FROM mart.fact_pasangan_kejadian)
    UNION ALL SELECT 'mart.fact_gempa_lokasi',     (SELECT count(*) FROM mart.fact_gempa_lokasi)
    UNION ALL SELECT 'dim.dim_waktu',              (SELECT count(*) FROM dim.dim_waktu)
    UNION ALL SELECT 'dim.dim_wilayah',            (SELECT count(*) FROM dim.dim_wilayah)
) x;

-- PERBANDINGAN
SELECT a.lapisan, a.jumlah AS sebelum, b.jumlah AS sesudah, b.jumlah - a.jumlah AS selisih
FROM ops.uji_idempoten a
JOIN ops.uji_idempoten b ON b.lapisan = a.lapisan AND b.label = 'sesudah'
WHERE a.label = 'sebelum'
ORDER BY a.lapisan;


-- =====================================================================
-- UJI-3  Uji negatif aturan DQ (data buruk tertangkap)
-- Memasukkan 1 baris palsu yang rusak, melihat hasil pemeriksaan, lalu
-- ROLLBACK sehingga tidak ada data yang benar-benar tersimpan.
-- Jalankan keempat perintah ini sekaligus (sorot semua, Alt+X).
-- Harapan: dq_error_codes memuat DQ03 (magnitudo 15) dan DQ06 (di luar kotak).
-- =====================================================================
BEGIN;
INSERT INTO stg.event_all (event_key, source, source_order, event_id, event_time_utc,
                           latitude, longitude, depth_km, magnitude, mag_type, region_text,
                           detail_sumber, n_versi, raw_id, run_id, record_hash)
VALUES ('UJI:NEGATIF-1', 'USGS', 2, 'NEGATIF-1', now() - interval '1 hour',
        40.0, 10.0, 10, 15.0, 'mw', 'baris uji negatif', 'uji', 1, -1, 'uji', 'uji');
SELECT event_key, dq_error_codes, dq_warn_codes
FROM dq.v_event_checked WHERE event_key = 'UJI:NEGATIF-1';
ROLLBACK;


-- =====================================================================
-- UJI-4  Peta: setiap titik punya teks popup dan wilayah administrasi
-- Harapan: tanpa_popup = 0 dan tanpa_provinsi = 0
-- =====================================================================
SELECT count(*)                                         AS jumlah_titik,
       count(*) FILTER (WHERE label_popup IS NULL)      AS tanpa_popup,
       count(*) FILTER (WHERE provinsi IS NULL)         AS tanpa_provinsi,
       count(*) FILTER (WHERE status_lokasi = 'Darat')  AS di_darat,
       count(*) FILTER (WHERE status_lokasi = 'Luar daratan') AS di_luar_daratan
FROM mart.v_peta_gempa;


-- =====================================================================
-- UJI-5  Aturan pencocokan dipatuhi
-- Harapan: semua kolom pelanggaran = 0
-- =====================================================================
SELECT
    count(*) FILTER (WHERE selisih_detik_abs > 60)  AS lewat_60_detik,
    count(*) FILTER (WHERE jarak_km > 100)          AS lewat_100_km,
    (SELECT count(*) FROM (
        SELECT event_key_a, sumber_b FROM mart.fact_pasangan_kejadian
        GROUP BY 1, 2 HAVING count(*) > 1) d)       AS kejadian_dipasangkan_ganda
FROM mart.fact_pasangan_kejadian;


-- =====================================================================
-- BUKTI-1  Kegagalan terkontrol dan pemulihannya (gerbang G6)
-- Tampilkan run yang gagal beserta run sukses sesudahnya.
-- =====================================================================
SELECT run_id, source, status, started_at AT TIME ZONE 'Asia/Jakarta' AS mulai_wib,
       rows_fetched, rows_inserted, rows_duplicate, reconciled, left(error, 80) AS error
FROM ops.run_manifest
WHERE started_at >= now() - interval '2 days'
ORDER BY started_at, source;


-- =====================================================================
-- BUKTI-2  Riwayat run untuk workbook bukti (20 run terakhir)
-- =====================================================================
SELECT run_id, source, status,
       started_at  AT TIME ZONE 'Asia/Jakarta' AS mulai_wib,
       finished_at AT TIME ZONE 'Asia/Jakarta' AS selesai_wib,
       window_start, window_end,
       rows_fetched, rows_inserted, rows_duplicate, reconciled
FROM ops.run_manifest
ORDER BY started_at DESC, source
LIMIT 20;


-- =====================================================================
-- BUKTI-3  Kesehatan pipeline (SLI/SLO)
-- =====================================================================
SELECT * FROM ops.v_sli_kesegaran;
SELECT * FROM ops.v_sli_keberhasilan;


-- =====================================================================
-- BUKTI-4  Scorecard DQ run terakhir
-- =====================================================================
SELECT * FROM dq.scorecard
WHERE run_ts = (SELECT max(run_ts) FROM dq.scorecard)
ORDER BY source, rule_code;


-- =====================================================================
-- BUKTI-5  Jumlah tabel (permintaan dosen: lebih dari 10 sumber/tabel)
-- =====================================================================
SELECT table_schema, count(*) AS jumlah_tabel
FROM information_schema.tables
WHERE table_schema IN ('raw', 'stg', 'dq', 'dim', 'mart', 'ops')
  AND table_type = 'BASE TABLE'
GROUP BY table_schema
ORDER BY table_schema;
