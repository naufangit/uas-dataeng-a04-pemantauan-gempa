-- =====================================================================
-- 20_postgis_referensi.sql  -  Data referensi spasial (scope B dan C)
--
-- SYARAT: PostGIS sudah terpasang di PostgreSQL (lihat BACA_DULU.md).
-- Jalankan di DBeaver pada database gempa_projek_uas: Alt+X.
-- Aman dijalankan berulang (IF NOT EXISTS; view dibuat ulang).
--
-- Alur:
--   load_referensi.py  ->  raw.ref_*                     (Python, append)
--   Hop referensi/*.hpl ->  stg.batas_wilayah, stg.sesar, stg.penduduk_provinsi
--   Hop dim_wilayah_admin.hpl -> dim.dim_wilayah_admin
--   Hop fact_gempa_lokasi.hpl -> mart.fact_gempa_lokasi
--   View mart.v_peta_gempa, v_kpi_provinsi, v_kpi_sesar
--
-- Catatan teknis: kolom geom di staging adalah GENERATED COLUMN. Hop hanya
-- mengisi kolom teks geom_wkt, lalu PostgreSQL membuat geom otomatis.
-- Dengan begitu pola Hop tetap Table input -> Table output.
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS postgis;

-- ---------------------------------------------------------------------
-- RAW: data referensi apa adanya (diisi scripts/load_referensi.py)
-- ---------------------------------------------------------------------
-- Batas wilayah geoBoundaries (ADM1 = provinsi, ADM2 = kabupaten/kota)
CREATE TABLE IF NOT EXISTS raw.ref_batas_wilayah (
    raw_id      bigserial PRIMARY KEY,
    run_id      text        NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    level       text        NOT NULL,              -- ADM1 | ADM2
    source_url  text        NOT NULL,
    record_key  text,                              -- shapeID geoBoundaries
    record_hash text        NOT NULL,
    payload     jsonb       NOT NULL,              -- satu feature GeoJSON utuh
    UNIQUE (level, record_hash)
);

-- Sesar aktif GEM Global Active Faults (hanya yang menyentuh kotak studi)
CREATE TABLE IF NOT EXISTS raw.ref_sesar (
    raw_id      bigserial PRIMARY KEY,
    run_id      text        NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    source_url  text        NOT NULL,
    record_key  text,                              -- catalog_id GEM
    record_hash text        NOT NULL UNIQUE,
    payload     jsonb       NOT NULL
);

-- Penduduk per provinsi (BPS), dari file CSV yang diisi manual
CREATE TABLE IF NOT EXISTS raw.ref_penduduk (
    raw_id      bigserial PRIMARY KEY,
    run_id      text        NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    source_file text        NOT NULL,
    record_key  text,                              -- provinsi|tahun
    record_hash text        NOT NULL UNIQUE,
    payload     jsonb       NOT NULL
);

-- ---------------------------------------------------------------------
-- STAGING (diisi Hop, Truncate = Y)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg.batas_wilayah (
    raw_id      bigint,
    run_id      text,
    level       text,
    kode        text,                              -- shapeID
    nama_asli   text,                              -- nama dari geoBoundaries
    iso         text,                              -- kode ISO provinsi (ADM1)
    geom_wkt    text,
    geom        geometry(MultiPolygon, 4326)
                GENERATED ALWAYS AS (ST_Multi(ST_GeomFromText(geom_wkt, 4326))) STORED,
    record_hash text
);
CREATE INDEX IF NOT EXISTS ix_stg_batas_wilayah_geom  ON stg.batas_wilayah USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_stg_batas_wilayah_level ON stg.batas_wilayah (level);

CREATE TABLE IF NOT EXISTS stg.sesar (
    raw_id              bigint,
    run_id              text,
    sesar_id            text,
    nama_sesar          text,
    slip_type           text,
    laju_geser_mm_tahun numeric,
    katalog             text,
    geom_wkt            text,
    geom                geometry(MultiLineString, 4326)
                        GENERATED ALWAYS AS (ST_Multi(ST_GeomFromText(geom_wkt, 4326))) STORED,
    record_hash         text
);
CREATE INDEX IF NOT EXISTS ix_stg_sesar_geom ON stg.sesar USING gist (geom);

CREATE TABLE IF NOT EXISTS stg.penduduk_provinsi (
    raw_id        bigint,
    run_id        text,
    provinsi_bps  text,
    tahun         integer,
    penduduk_ribu numeric,
    sumber        text,
    record_hash   text
);

-- ---------------------------------------------------------------------
-- DIMENSI wilayah administrasi (satu baris = satu kabupaten/kota)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim.dim_wilayah_admin (
    kabupaten_key          text PRIMARY KEY,       -- shapeID ADM2
    kabupaten              text,
    provinsi               text,                   -- nama Indonesia, 34 provinsi
    kode_provinsi          text,                   -- ISO, mis. ID-MA
    luas_km2               numeric,
    penduduk_provinsi_ribu numeric,
    tahun_penduduk         integer
);

-- ---------------------------------------------------------------------
-- MART: lokasi administratif tiap kejadian (grain sama dengan fact_gempa)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mart.fact_gempa_lokasi (
    event_key              text PRIMARY KEY,
    source                 text,
    kabupaten_key          text,
    kabupaten              text,
    provinsi               text,
    status_lokasi          text,                   -- Darat | Luar daratan (laut atau negara tetangga)
    jarak_ke_wilayah_km    numeric,                -- 0 bila di darat
    nama_sesar_terdekat    text,
    jenis_sesar            text,
    jarak_sesar_km         numeric,
    penduduk_provinsi_ribu numeric
);

-- ---------------------------------------------------------------------
-- VIEW untuk peta dan dashboard
-- ---------------------------------------------------------------------
-- Peta: satu baris = satu titik gempa (satu lembaga).
-- label_popup = teks yang muncul saat penanda diklik.
DROP VIEW IF EXISTS mart.v_peta_gempa CASCADE;   -- CASCADE: ops.v_rekonsiliasi_lapisan (30_ops_sli.sql) bergantung pada view ini; jalankan 30_ops_sli.sql lagi sesudahnya
CREATE VIEW mart.v_peta_gempa AS
SELECT
    f.event_key,
    f.source                                           AS lembaga,
    f.event_time_utc,
    f.event_time_utc AT TIME ZONE 'Asia/Jakarta'       AS waktu_wib,
    f.latitude,
    f.longitude,
    f.magnitude,
    f.mag_type,
    f.depth_km,
    f.kelas_magnitudo,
    w.zona_perkiraan,
    l.provinsi,
    l.kabupaten,
    l.status_lokasi,
    l.jarak_ke_wilayah_km,
    l.nama_sesar_terdekat,
    l.jarak_sesar_km,
    f.n_lembaga_mencatat,
    f.lembaga_lain,
    f.region_text                                      AS keterangan_sumber,
    f.source || ' M' || round(f.magnitude, 1) || ' - '
        || CASE
               WHEN l.provinsi IS NULL THEN w.zona_perkiraan
               WHEN l.status_lokasi = 'Darat' THEN l.kabupaten || ', ' || l.provinsi
               ELSE 'Luar daratan, ' || round(l.jarak_ke_wilayah_km) || ' km dari ' || l.kabupaten || ', ' || l.provinsi
           END
        || ' - tercatat di ' || f.n_lembaga_mencatat || ' lembaga'  AS label_popup
FROM mart.fact_gempa f
JOIN dim.dim_wilayah w            ON w.wilayah_key = f.wilayah_key
LEFT JOIN mart.fact_gempa_lokasi l ON l.event_key = f.event_key;

-- Gempa per provinsi terdekat (laut ikut dihitung ke provinsi terdekat)
DROP VIEW IF EXISTS mart.v_kpi_provinsi;
CREATE VIEW mart.v_kpi_provinsi AS
SELECT
    l.provinsi,
    round(sum(1.0 / f.n_lembaga_mencatat), 1)                          AS perkiraan_jumlah_gempa,
    round(sum(f.is_m5_plus * 1.0 / f.n_lembaga_mencatat), 1)           AS perkiraan_gempa_m5_plus,
    round(sum(CASE WHEN l.status_lokasi = 'Darat' THEN 1.0 ELSE 0 END
              / f.n_lembaga_mencatat), 1)                              AS perkiraan_gempa_di_darat,
    max(f.magnitude)                                                   AS magnitudo_terbesar,
    max(l.penduduk_provinsi_ribu)                                      AS penduduk_ribu
FROM mart.fact_gempa f
JOIN mart.fact_gempa_lokasi l ON l.event_key = f.event_key
WHERE l.provinsi IS NOT NULL
GROUP BY l.provinsi;

-- Seberapa dekat gempa dengan sesar aktif yang dipetakan?
DROP VIEW IF EXISTS mart.v_kpi_sesar;
CREATE VIEW mart.v_kpi_sesar AS
SELECT
    CASE
        WHEN l.jarak_sesar_km IS NULL  THEN '5. Tidak diketahui'
        WHEN l.jarak_sesar_km <= 25    THEN '1. <= 25 km'
        WHEN l.jarak_sesar_km <= 50    THEN '2. 25-50 km'
        WHEN l.jarak_sesar_km <= 100   THEN '3. 50-100 km'
        ELSE                                '4. > 100 km'
    END                                         AS kelompok_jarak_sesar,
    round(sum(1.0 / f.n_lembaga_mencatat), 1)   AS perkiraan_jumlah_gempa,
    round(avg(f.magnitude), 2)                  AS rata_magnitudo
FROM mart.fact_gempa f
JOIN mart.fact_gempa_lokasi l ON l.event_key = f.event_key
GROUP BY 1;
