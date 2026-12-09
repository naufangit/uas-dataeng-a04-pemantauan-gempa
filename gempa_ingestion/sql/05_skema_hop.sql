-- =====================================================================
-- 05_skema_hop.sql  -  Skema lapisan STAGING, DQ, DIMENSI, MART + fungsi util
--
-- Objek-objek ini dipakai oleh pipeline Apache Hop (Table input / Table
-- output dengan Truncate = Y), tetapi DDL-nya belum ada di folder sql/.
-- Isinya diambil dari dump database kelompok (gempa_projek_uas, 26 Nov 2026)
-- dan dibuat aman dijalankan berulang (IF NOT EXISTS / OR REPLACE).
--
-- Urutan menjalankan di database baru:
--   01_init.sql -> 05_skema_hop.sql -> 20_postgis_referensi.sql
--   -> 10_kpi_views.sql -> 30_ops_sli.sql
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS util;
CREATE SCHEMA IF NOT EXISTS stg;
CREATE SCHEMA IF NOT EXISTS dq;
CREATE SCHEMA IF NOT EXISTS dim;
CREATE SCHEMA IF NOT EXISTS mart;

-- ---------------------------------------------------------------------
-- UTIL: fungsi bantu yang dipanggil query Hop
-- ---------------------------------------------------------------------
-- Jarak great-circle (haversine) dalam km
CREATE OR REPLACE FUNCTION util.jarak_km(lat1 numeric, lon1 numeric, lat2 numeric, lon2 numeric)
RETURNS numeric LANGUAGE sql IMMUTABLE AS $$
SELECT round((2 * 6371.0088 * asin(least(1.0, sqrt(
         power(sin(radians((lat2 - lat1)::float8) / 2), 2)
       + cos(radians(lat1::float8)) * cos(radians(lat2::float8))
         * power(sin(radians((lon2 - lon1)::float8) / 2), 2)))))::numeric, 2)$$;

-- Teks -> numeric; teks kosong/tidak valid -> NULL (tidak error)
CREATE OR REPLACE FUNCTION util.to_num(p text)
RETURNS numeric LANGUAGE plpgsql IMMUTABLE AS $$
BEGIN
  IF p IS NULL OR btrim(p) = '' THEN
    RETURN NULL;
  END IF;
  RETURN btrim(p)::numeric;
EXCEPTION WHEN others THEN
  RETURN NULL;
END$$;

-- Teks waktu -> timestamptz UTC (tanpa zona dianggap UTC)
CREATE OR REPLACE FUNCTION util.to_ts_utc(p text)
RETURNS timestamptz LANGUAGE plpgsql STABLE AS $_$
DECLARE
  s text := btrim(p);
BEGIN
  IF s IS NULL OR s = '' THEN
    RETURN NULL;
  END IF;
  IF s ~ '[0-9]{2}:[0-9]{2}(:[0-9]{2}([.][0-9]+)?)?(Z|z|[+-][0-9]{2}(:?[0-9]{2})?)$' THEN
    RETURN s::timestamptz;
  END IF;
  RETURN s::timestamp AT TIME ZONE 'UTC';
EXCEPTION WHEN others THEN
  RETURN NULL;
END$_$;

-- Kunci sel grid 1x1 derajat di kotak studi; di luar kotak -> -1
CREATE OR REPLACE FUNCTION util.wilayah_key(lat numeric, lon numeric)
RETURNS integer LANGUAGE sql IMMUTABLE AS $$
SELECT CASE
  WHEN lat IS NULL OR lon IS NULL THEN -1
  WHEN lat < -11 OR lat > 6 OR lon < 94 OR lon > 142 THEN -1
  ELSE ((least(floor(lat), 5) + 90) * 1000 + (least(floor(lon), 141) + 180))::integer
END$$;

-- ---------------------------------------------------------------------
-- STAGING per sumber (diisi Hop staging/*.hpl, Truncate = Y)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg.bmkg_event (
    raw_id bigint PRIMARY KEY,
    run_id text,
    endpoint text,
    source_file text,
    event_id text,
    event_time_utc timestamptz,
    tanggal_wib text,
    jam_wib text,
    latitude numeric(9,5),
    longitude numeric(9,5),
    depth_km numeric(8,2),
    magnitude numeric(4,2),
    mag_type text,
    region text,
    potensi text,
    dirasakan text,
    record_hash text
);

CREATE TABLE IF NOT EXISTS stg.usgs_event (
    raw_id bigint PRIMARY KEY,
    run_id text,
    event_id text,
    event_time_utc timestamptz,
    updated_time_utc timestamptz,
    latitude numeric(9,5),
    longitude numeric(9,5),
    depth_km numeric(8,2),
    magnitude numeric(4,2),
    mag_type text,
    place text,
    status text,
    event_type text,
    net text,
    record_hash text
);

CREATE TABLE IF NOT EXISTS stg.emsc_event (
    raw_id bigint PRIMARY KEY,
    run_id text,
    event_id text,
    unid text,
    event_time_utc timestamptz,
    updated_time_utc timestamptz,
    latitude numeric(9,5),
    longitude numeric(9,5),
    depth_km numeric(8,2),
    magnitude numeric(4,2),
    mag_type text,
    region text,
    author text,
    event_type text,
    record_hash text
);

CREATE TABLE IF NOT EXISTS stg.gfz_event (
    raw_id bigint PRIMARY KEY,
    run_id text,
    event_id text,
    event_time_utc timestamptz,
    latitude numeric(9,5),
    longitude numeric(9,5),
    depth_km numeric(8,2),
    magnitude numeric(4,2),
    mag_type text,
    mag_author text,
    author text,
    catalog text,
    contributor text,
    contributor_id text,
    location_name text,
    event_type text,
    column_count integer,
    record_hash text
);

-- Gabungan 4 lembaga, satu baris = versi terbaru satu kejadian per lembaga
CREATE TABLE IF NOT EXISTS stg.event_all (
    event_key text PRIMARY KEY,
    source text,
    source_order integer,
    event_id text,
    event_time_utc timestamptz,
    latitude numeric(9,5),
    longitude numeric(9,5),
    depth_km numeric(8,2),
    magnitude numeric(4,2),
    mag_type text,
    region_text text,
    detail_sumber text,
    n_versi integer,
    raw_id bigint,
    run_id text,
    record_hash text
);

-- ---------------------------------------------------------------------
-- DQ: aturan, hasil lolos, karantina, scorecard
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dq.rule (
    rule_code text PRIMARY KEY,
    rule_name text NOT NULL,
    severity  text NOT NULL,
    deskripsi text
);

INSERT INTO dq.rule (rule_code, rule_name, severity, deskripsi) VALUES
 ('DQ01', 'Waktu kejadian wajib ada', 'ERROR', 'event_time_utc tidak boleh kosong'),
 ('DQ02', 'Waktu tidak di masa depan', 'ERROR', 'event_time_utc tidak boleh lebih dari 1 jam setelah waktu sekarang'),
 ('DQ03', 'Magnitudo wajib ada dan 0 sampai 10', 'ERROR', 'magnitude tidak kosong dan berada pada rentang 0 sampai 10'),
 ('DQ04', 'Koordinat wajib ada dan valid', 'ERROR', 'lintang -90 sampai 90 dan bujur -180 sampai 180'),
 ('DQ05', 'Kedalaman pada rentang wajar', 'ERROR', 'depth_km bila terisi harus -5 sampai 800 km'),
 ('DQ06', 'Di dalam wilayah studi', 'ERROR', 'lintang -11 sampai 6 dan bujur 94 sampai 142'),
 ('DQ07', 'Kunci kejadian ada dan unik', 'ERROR', 'event_id tidak kosong dan tidak ganda per lembaga'),
 ('DQ08', 'Lokasi menyebut negara lain', 'WARN', 'teks lokasi menyebut Filipina, Malaysia, Timor Leste, PNG, atau Australia'),
 ('DQ09', 'Jenis magnitudo tidak tersedia', 'WARN', 'mag_type kosong (BMKG memang tidak menyediakannya)'),
 ('DQ10', 'Kedalaman tidak tersedia', 'WARN', 'depth_km kosong')
ON CONFLICT (rule_code) DO UPDATE
   SET rule_name = EXCLUDED.rule_name, severity = EXCLUDED.severity, deskripsi = EXCLUDED.deskripsi;

CREATE TABLE IF NOT EXISTS dq.event_clean (
    event_key text PRIMARY KEY,
    source text,
    source_order integer,
    event_id text,
    event_time_utc timestamptz,
    latitude numeric(9,5),
    longitude numeric(9,5),
    depth_km numeric(8,2),
    magnitude numeric(4,2),
    mag_type text,
    region_text text,
    detail_sumber text,
    n_versi integer,
    raw_id bigint,
    run_id text,
    record_hash text,
    dq_warn_codes text,
    dq_checked_at timestamptz
);

CREATE TABLE IF NOT EXISTS dq.quarantine (
    event_key text PRIMARY KEY,
    source text,
    source_order integer,
    event_id text,
    event_time_utc timestamptz,
    latitude numeric(9,5),
    longitude numeric(9,5),
    depth_km numeric(8,2),
    magnitude numeric(4,2),
    mag_type text,
    region_text text,
    detail_sumber text,
    n_versi integer,
    raw_id bigint,
    run_id text,
    record_hash text,
    dq_error_codes text,
    dq_warn_codes text,
    quarantined_at timestamptz
);

CREATE TABLE IF NOT EXISTS dq.scorecard (
    run_ts timestamptz,
    source text,
    rule_code text,
    rule_name text,
    severity text,
    n_diperiksa bigint,
    n_gagal bigint,
    persen_lolos numeric(6,2)
);

-- Pemeriksaan DQ per baris stg.event_all.
-- dq_error_codes terisi -> karantina; dq_warn_codes hanya peringatan.
CREATE OR REPLACE VIEW dq.v_event_checked AS
SELECT e.event_key, e.source, e.source_order, e.event_id, e.event_time_utc,
       e.latitude, e.longitude, e.depth_km, e.magnitude, e.mag_type, e.region_text,
       e.detail_sumber, e.n_versi, e.raw_id, e.run_id, e.record_hash,
       NULLIF(concat_ws(',',
           CASE WHEN e.event_time_utc IS NULL THEN 'DQ01' END,
           CASE WHEN e.event_time_utc > now() + interval '1 hour' THEN 'DQ02' END,
           CASE WHEN e.magnitude IS NULL OR e.magnitude < 0 OR e.magnitude > 10 THEN 'DQ03' END,
           CASE WHEN e.latitude IS NULL OR e.longitude IS NULL
                  OR abs(e.latitude) > 90 OR abs(e.longitude) > 180 THEN 'DQ04' END,
           CASE WHEN e.depth_km < -5 OR e.depth_km > 800 THEN 'DQ05' END,
           CASE WHEN e.latitude IS NOT NULL AND e.longitude IS NOT NULL
                 AND NOT (e.latitude BETWEEN -11 AND 6 AND e.longitude BETWEEN 94 AND 142) THEN 'DQ06' END,
           CASE WHEN e.event_id IS NULL OR d.n_kunci > 1 THEN 'DQ07' END
       ), '') AS dq_error_codes,
       NULLIF(concat_ws(',',
           CASE WHEN e.region_text ~* '(philippines|filipina|malaysia|timor.leste|east timor|papua new guinea|australia)' THEN 'DQ08' END,
           CASE WHEN e.mag_type IS NULL THEN 'DQ09' END,
           CASE WHEN e.depth_km IS NULL THEN 'DQ10' END
       ), '') AS dq_warn_codes
FROM stg.event_all e
LEFT JOIN (
    SELECT source, event_id, count(*) AS n_kunci
    FROM stg.event_all
    WHERE event_id IS NOT NULL
    GROUP BY source, event_id
) d ON d.source = e.source AND d.event_id = e.event_id;

CREATE OR REPLACE VIEW dq.v_scorecard_terakhir AS
SELECT run_ts, source, rule_code, rule_name, severity, n_diperiksa, n_gagal, persen_lolos
FROM dq.scorecard
WHERE run_ts = (SELECT max(run_ts) FROM dq.scorecard);

-- ---------------------------------------------------------------------
-- DIMENSI (diisi Hop dim/*.hpl, Truncate = Y)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim.dim_sumber (
    sumber_key integer PRIMARY KEY,
    kode_sumber text,
    nama_lembaga text,
    negara text,
    cara_ambil text,
    format_data text,
    url_sumber text
);

CREATE TABLE IF NOT EXISTS dim.dim_waktu (
    tanggal_key integer PRIMARY KEY,
    tanggal date,
    tahun integer,
    bulan integer,
    tahun_bulan text,
    nama_hari text,
    akhir_pekan integer
);

CREATE TABLE IF NOT EXISTS dim.dim_wilayah (
    wilayah_key integer PRIMARY KEY,
    lat_bawah numeric(6,2),
    lon_kiri numeric(6,2),
    lat_tengah numeric(6,2),
    lon_tengah numeric(6,2),
    zona_perkiraan text
);

-- ---------------------------------------------------------------------
-- MART (diisi Hop mart/*.hpl, Truncate = Y)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mart.fact_pasangan_kejadian (
    pasangan_key text PRIMARY KEY,
    pasangan_lembaga text,
    sumber_a text,
    event_key_a text,
    sumber_b text,
    event_key_b text,
    waktu_a timestamptz,
    waktu_b timestamptz,
    selisih_detik numeric(10,3),
    selisih_detik_abs numeric(10,3),
    jarak_km numeric(10,2),
    magnitude_a numeric(4,2),
    magnitude_b numeric(4,2),
    mag_type_a text,
    mag_type_b text,
    selisih_mag numeric(5,2),
    selisih_mag_abs numeric(5,2),
    kedalaman_a numeric(8,2),
    kedalaman_b numeric(8,2),
    selisih_kedalaman_km numeric(8,2),
    tanggal_key integer,
    wilayah_key integer,
    is_m5_plus integer
);

CREATE TABLE IF NOT EXISTS mart.fact_gempa (
    event_key text PRIMARY KEY,
    sumber_key integer,
    tanggal_key integer,
    wilayah_key integer,
    source text,
    event_id text,
    event_time_utc timestamptz,
    latitude numeric(9,5),
    longitude numeric(9,5),
    depth_km numeric(8,2),
    magnitude numeric(4,2),
    mag_type text,
    kelas_magnitudo text,
    is_m5_plus integer,
    n_lembaga_mencatat integer,
    lembaga_lain text,
    region_text text,
    n_versi integer,
    dq_warn_codes text
);
