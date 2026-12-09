-- =====================================================================
-- 10_kpi_views.sql  -  View KPI (versi final)
--
-- Tiga pertanyaan analitik di proposal dan view yang menjawabnya:
--   Q1  Berapa banyak gempa M >= 5,0 per bulan dan per wilayah?
--       -> mart.v_kpi_q1_m5_per_bulan  (per bulan, gempa unik)
--       -> mart.v_kpi_provinsi         (per provinsi, ada di 20_postgis_referensi.sql)
--       -> mart.v_kpi_bulanan          (rincian per bulan dan lembaga)
--   Q2  Berapa selisih rata-rata magnitudo antar-lembaga untuk gempa yang sama?
--       -> mart.v_kpi_q1_selisih_pasangan  (nama view lama; isinya selisih
--          magnitudo, waktu, jarak, dan kedalaman per pasangan lembaga)
--   Q3  Berapa persen gempa M >= 5,0 yang tercatat di lebih dari satu lembaga?
--       -> mart.v_kpi_q2_cakupan           (nama view lama)
-- Catatan: nama view tidak diubah supaya objek yang sudah ada di database
-- tetap berlaku; yang disesuaikan adalah penomoran di proposal dan dashboard.
-- Tambahan di luar tiga pertanyaan awal: v_kpi_q3_frekuensi_wilayah,
-- v_kpi_q3_inkonsistensi_wilayah, v_kpi_sesar.
-- Jalankan di DBeaver pada database gempa_projek_uas: Alt+X.
-- Aman dijalankan berulang (view dihapus lalu dibuat ulang).
-- View peta (mart.v_peta_gempa) ada di 20_postgis_referensi.sql karena
-- memakai data wilayah administrasi.
-- =====================================================================

-- Q2 (proposal): Seberapa besar selisih antar-lembaga untuk gempa yang sama?
DROP VIEW IF EXISTS mart.v_kpi_q1_selisih_pasangan;
CREATE VIEW mart.v_kpi_q1_selisih_pasangan AS
SELECT
    pasangan_lembaga,
    count(*)                                   AS jumlah_pasangan,
    round(avg(jarak_km), 2)                    AS rata_jarak_km,
    round(avg(selisih_detik_abs), 2)           AS rata_selisih_detik,
    round(avg(selisih_mag_abs), 2)             AS rata_selisih_magnitudo,
    round(avg(abs(selisih_kedalaman_km)), 2)   AS rata_selisih_kedalaman_km
FROM mart.fact_pasangan_kejadian
GROUP BY pasangan_lembaga;

-- Q3 (proposal): Gempa M >= 5,0: berapa persen yang dicatat lembaga lain juga?
-- Hanya dihitung pada PERIODE BERSAMA, yaitu rentang waktu ketika keempat
-- lembaga sama-sama punya data. Tanpa ini, lembaga yang datanya lebih
-- panjang (mis. BMKG) terlihat "tidak tercatat" padahal pembandingnya
-- memang belum diambil.
DROP VIEW IF EXISTS mart.v_kpi_q2_cakupan;
CREATE VIEW mart.v_kpi_q2_cakupan AS
WITH per_lembaga AS (
    SELECT source, min(event_time_utc) AS awal, max(event_time_utc) AS akhir
    FROM mart.fact_gempa
    GROUP BY source
),
periode AS (
    SELECT max(awal) AS mulai, min(akhir) AS selesai FROM per_lembaga
)
SELECT
    f.source                                                     AS lembaga,
    count(*)                                                     AS jumlah_gempa_m5,
    count(*) FILTER (WHERE f.n_lembaga_mencatat >= 2)            AS dicatat_2_lembaga_atau_lebih,
    count(*) FILTER (WHERE f.n_lembaga_mencatat = 4)             AS dicatat_4_lembaga,
    round(100.0 * count(*) FILTER (WHERE f.n_lembaga_mencatat >= 2) / count(*), 1) AS persen_2_atau_lebih,
    round(100.0 * count(*) FILTER (WHERE f.n_lembaga_mencatat = 4) / count(*), 1)  AS persen_4_lembaga,
    p.mulai                                                      AS periode_mulai,
    p.selesai                                                    AS periode_selesai
FROM mart.fact_gempa f
CROSS JOIN periode p
WHERE f.is_m5_plus = 1
  AND f.event_time_utc BETWEEN p.mulai AND p.selesai
GROUP BY f.source, p.mulai, p.selesai;

-- Tambahan A: Zona mana yang paling sering gempa? (zona grid, bukan administrasi)
-- 1.0 / n_lembaga_mencatat supaya gempa yang sama tidak terhitung berkali-kali
DROP VIEW IF EXISTS mart.v_kpi_q3_frekuensi_wilayah;
CREATE VIEW mart.v_kpi_q3_frekuensi_wilayah AS
SELECT
    w.zona_perkiraan,
    count(*)                                   AS jumlah_catatan,
    round(sum(1.0 / f.n_lembaga_mencatat), 1)  AS perkiraan_jumlah_gempa,
    round(avg(f.magnitude), 2)                 AS rata_magnitudo
FROM mart.fact_gempa f
JOIN dim.dim_wilayah w ON w.wilayah_key = f.wilayah_key
GROUP BY w.zona_perkiraan;

-- Tambahan B: Zona mana yang paling tidak konsisten antar-lembaga?
DROP VIEW IF EXISTS mart.v_kpi_q3_inkonsistensi_wilayah;
CREATE VIEW mart.v_kpi_q3_inkonsistensi_wilayah AS
SELECT
    w.zona_perkiraan,
    count(*)                          AS jumlah_pasangan,
    round(avg(p.jarak_km), 2)         AS rata_jarak_km,
    round(avg(p.selisih_mag_abs), 2)  AS rata_selisih_magnitudo
FROM mart.fact_pasangan_kejadian p
JOIN dim.dim_wilayah w ON w.wilayah_key = p.wilayah_key
GROUP BY w.zona_perkiraan;

-- Q1 (proposal), per bulan: berapa gempa M >= 5,0 per bulan?
-- perkiraan_gempa_m5 menghitung gempa yang sama (dicatat beberapa lembaga) satu kali:
-- tiap catatan diberi bobot 1 / n_lembaga_mencatat. Kolom catatan_* adalah
-- jumlah catatan mentah tiap lembaga.
DROP VIEW IF EXISTS mart.v_kpi_q1_m5_per_bulan;
CREATE VIEW mart.v_kpi_q1_m5_per_bulan AS
SELECT
    t.tahun_bulan,
    COALESCE(round(sum(1.0 / f.n_lembaga_mencatat) FILTER (WHERE f.is_m5_plus = 1), 0), 0) AS perkiraan_gempa_m5,
    count(*) FILTER (WHERE f.is_m5_plus = 1 AND upper(f.source) = 'BMKG') AS catatan_bmkg,
    count(*) FILTER (WHERE f.is_m5_plus = 1 AND upper(f.source) = 'USGS') AS catatan_usgs,
    count(*) FILTER (WHERE f.is_m5_plus = 1 AND upper(f.source) = 'EMSC') AS catatan_emsc,
    count(*) FILTER (WHERE f.is_m5_plus = 1 AND upper(f.source) = 'GFZ')  AS catatan_gfz
FROM mart.fact_gempa f
JOIN dim.dim_waktu t ON t.tanggal_key = f.tanggal_key
GROUP BY t.tahun_bulan;

-- Rincian: jumlah gempa per bulan dan lembaga (semua magnitudo)
DROP VIEW IF EXISTS mart.v_kpi_bulanan;
CREATE VIEW mart.v_kpi_bulanan AS
SELECT
    t.tahun_bulan,
    f.source                                  AS lembaga,
    count(*)                                  AS jumlah_gempa,
    count(*) FILTER (WHERE f.is_m5_plus = 1)  AS jumlah_m5_plus
FROM mart.fact_gempa f
JOIN dim.dim_waktu t ON t.tanggal_key = f.tanggal_key
GROUP BY t.tahun_bulan, f.source;

-- Ringkasan satu baris untuk kartu angka di dashboard
DROP VIEW IF EXISTS mart.v_kpi_ringkasan;
CREATE VIEW mart.v_kpi_ringkasan AS
SELECT
    (SELECT count(*) FROM mart.fact_gempa)                                       AS jumlah_catatan,
    (SELECT round(sum(1.0 / n_lembaga_mencatat)) FROM mart.fact_gempa)           AS perkiraan_gempa_unik,
    (SELECT count(*) FROM mart.fact_pasangan_kejadian)                           AS jumlah_pasangan,
    (SELECT max(magnitude) FROM mart.fact_gempa)                                 AS magnitudo_terbesar,
    (SELECT min(event_time_utc) FROM mart.fact_gempa)                            AS data_mulai,
    (SELECT max(event_time_utc) FROM mart.fact_gempa)                            AS data_sampai;
