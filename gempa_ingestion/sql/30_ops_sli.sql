-- =====================================================================
-- 30_ops_sli.sql  -  Kesehatan pipeline (SLI/SLO) dan rekonsiliasi
-- Jalankan di DBeaver: Alt+X. Aman dijalankan berulang.
--
-- SLO yang dipakai (boleh disesuaikan, tulis juga di laporan):
--   SLO-1 Kesegaran : data tiap sumber tidak lebih tua dari 24 jam
--                     (diukur dari run sukses terakhir)
--   SLO-2 Keandalan : >= 95% run sukses dalam 30 hari terakhir
--   SLO-3 Kebenaran : semua cek rekonsiliasi antar-lapisan LULUS
-- =====================================================================

-- SLI-1: kesegaran per sumber
DROP VIEW IF EXISTS ops.v_sli_kesegaran;
CREATE VIEW ops.v_sli_kesegaran AS
SELECT
    source,
    max(finished_at) FILTER (WHERE status = 'success')                       AS sukses_terakhir,
    round(CAST(extract(epoch FROM now() - max(finished_at) FILTER (WHERE status = 'success')) / 3600
               AS numeric), 1)                                               AS jam_sejak_sukses,
    CASE WHEN now() - max(finished_at) FILTER (WHERE status = 'success') <= interval '24 hours'
         THEN 'MEMENUHI' ELSE 'TIDAK MEMENUHI' END                           AS slo_24_jam
FROM ops.run_manifest
WHERE source IN ('bmkg', 'usgs', 'emsc', 'gfz')     -- data referensi tidak diukur kesegarannya
GROUP BY source;

-- SLI-2: persentase run sukses 30 hari terakhir per sumber
DROP VIEW IF EXISTS ops.v_sli_keberhasilan;
CREATE VIEW ops.v_sli_keberhasilan AS
SELECT
    source,
    count(*)                                                       AS jumlah_run,
    count(*) FILTER (WHERE status = 'success')                     AS run_sukses,
    count(*) FILTER (WHERE status = 'failed')                      AS run_gagal,
    round(100.0 * count(*) FILTER (WHERE status = 'success') / count(*), 1) AS persen_sukses,
    CASE WHEN 100.0 * count(*) FILTER (WHERE status = 'success') / count(*) >= 95
         THEN 'MEMENUHI' ELSE 'TIDAK MEMENUHI' END                 AS slo_95_persen
FROM ops.run_manifest
WHERE started_at >= now() - interval '30 days'
  AND source IN ('bmkg', 'usgs', 'emsc', 'gfz')
GROUP BY source;

-- SLI-3: rekonsiliasi antar-lapisan. Setiap baris = satu cek.
DROP VIEW IF EXISTS ops.v_rekonsiliasi_lapisan;
CREATE VIEW ops.v_rekonsiliasi_lapisan AS
WITH cek AS (
    SELECT 'R1 raw.bmkg_event = stg.bmkg_event' AS cek,
           (SELECT count(*) FROM raw.bmkg_event) AS kiri, (SELECT count(*) FROM stg.bmkg_event) AS kanan
    UNION ALL
    SELECT 'R2 raw.usgs_event = stg.usgs_event',
           (SELECT count(*) FROM raw.usgs_event), (SELECT count(*) FROM stg.usgs_event)
    UNION ALL
    SELECT 'R3 raw.emsc_event = stg.emsc_event',
           (SELECT count(*) FROM raw.emsc_event), (SELECT count(*) FROM stg.emsc_event)
    UNION ALL
    SELECT 'R4 raw.gfz_event = stg.gfz_event',
           (SELECT count(*) FROM raw.gfz_event), (SELECT count(*) FROM stg.gfz_event)
    UNION ALL
    SELECT 'R5 stg.event_all = dq.event_clean + dq.quarantine',
           (SELECT count(*) FROM stg.event_all),
           (SELECT count(*) FROM dq.event_clean) + (SELECT count(*) FROM dq.quarantine)
    UNION ALL
    SELECT 'R6 dq.event_clean = mart.fact_gempa',
           (SELECT count(*) FROM dq.event_clean), (SELECT count(*) FROM mart.fact_gempa)
    UNION ALL
    SELECT 'R7 mart.fact_gempa = mart.fact_gempa_lokasi',
           (SELECT count(*) FROM mart.fact_gempa), (SELECT count(*) FROM mart.fact_gempa_lokasi)
    UNION ALL
    SELECT 'R8 mart.fact_gempa = mart.v_peta_gempa',
           (SELECT count(*) FROM mart.fact_gempa), (SELECT count(*) FROM mart.v_peta_gempa)
    UNION ALL
    SELECT 'R9 fact_gempa tanpa pasangan dimensi (harus 0)',
           (SELECT count(*) FROM mart.fact_gempa f
             WHERE NOT EXISTS (SELECT 1 FROM dim.dim_waktu t   WHERE t.tanggal_key = f.tanggal_key)
                OR NOT EXISTS (SELECT 1 FROM dim.dim_wilayah w WHERE w.wilayah_key = f.wilayah_key)
                OR NOT EXISTS (SELECT 1 FROM dim.dim_sumber s  WHERE s.sumber_key  = f.sumber_key)),
           0
    UNION ALL
    SELECT 'R10 run ingestion tidak cocok rekonsiliasi (harus 0)',
           (SELECT count(*) FROM ops.run_manifest WHERE status = 'success' AND reconciled IS FALSE),
           0
)
SELECT cek, kiri, kanan,
       CASE WHEN kiri = kanan THEN 'LULUS' ELSE 'GAGAL' END AS hasil
FROM cek;
