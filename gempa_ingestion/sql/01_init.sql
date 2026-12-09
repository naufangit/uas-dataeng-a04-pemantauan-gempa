-- =====================================================================
-- 01_init.sql  -  Skema untuk tahap INGESTION (lapisan raw + ops)
-- Aman dijalankan berulang kali (IF NOT EXISTS).
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS raw;   -- data mentah apa adanya + jejak asal
CREATE SCHEMA IF NOT EXISTS ops;   -- catatan operasional (run manifest, watermark)

-- ---------------------------------------------------------------------
-- OPS: satu baris per (run, sumber). Bukti bahwa pipeline berjalan.
-- rekonsiliasi: rows_fetched = rows_inserted + rows_duplicate
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ops.run_manifest (
    run_id         text        NOT NULL,
    source         text        NOT NULL,           -- bmkg | usgs | emsc | gfz
    started_at     timestamptz NOT NULL,
    finished_at    timestamptz,
    status         text        NOT NULL CHECK (status IN ('running','success','failed')),
    request_info   text,                           -- URL atau folder sumber
    window_start   timestamptz,                    -- rentang waktu kejadian yang diminta (API)
    window_end     timestamptz,
    api_count      integer,                        -- jumlah yang dilaporkan API (bila ada)
    rows_fetched   integer,                        -- baris yang diterima dari sumber
    rows_inserted  integer,                        -- baris baru masuk raw
    rows_duplicate integer,                        -- baris sudah ada (diabaikan)
    reconciled     boolean,                        -- fetched = inserted + duplicate (dan sesuai api_count)
    error          text,
    PRIMARY KEY (run_id, source)
);

-- Penanda "terakhir sampai mana" untuk pengambilan inkremental
CREATE TABLE IF NOT EXISTS ops.watermark (
    source          text PRIMARY KEY,
    last_event_time timestamptz NOT NULL,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    run_id          text
);

-- File snapshot BMKG yang sudah dimuat (supaya tidak diproses dua kali)
CREATE TABLE IF NOT EXISTS ops.ingested_file (
    file_name    text PRIMARY KEY,                 -- mis. gempaterkini/gempaterkini_2026...json
    sha256       text NOT NULL,
    record_count integer NOT NULL,
    run_id       text NOT NULL,
    ingested_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- RAW: satu baris = satu kejadian (record) persis seperti dari sumber.
-- record_hash = SHA-256 dari isi record. Isi sama -> tidak dobel (idempoten).
-- Isi berubah (mis. USGS merevisi magnitudo) -> baris baru (riwayat tersimpan).
-- Tidak ada pembersihan atau perubahan tipe di lapisan ini.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw.bmkg_event (
    raw_id      bigserial PRIMARY KEY,
    run_id      text        NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    endpoint    text        NOT NULL,              -- autogempa | gempaterkini | gempadirasakan
    source_file text        NOT NULL,              -- file snapshot asal
    record_hash text        NOT NULL,
    payload     jsonb       NOT NULL,
    UNIQUE (endpoint, record_hash)
);

CREATE TABLE IF NOT EXISTS raw.usgs_event (
    raw_id      bigserial PRIMARY KEY,
    run_id      text        NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    source_url  text        NOT NULL,
    record_key  text,                              -- id USGS, mis. us7000tyxi
    record_hash text        NOT NULL UNIQUE,
    payload     jsonb       NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.emsc_event (
    raw_id      bigserial PRIMARY KEY,
    run_id      text        NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    source_url  text        NOT NULL,
    record_key  text,                              -- id EMSC, mis. 20261119_0000009
    record_hash text        NOT NULL UNIQUE,
    payload     jsonb       NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.gfz_event (
    raw_id      bigserial PRIMARY KEY,
    run_id      text        NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    source_url  text        NOT NULL,
    record_key  text,                              -- EventID GFZ, mis. gfz2026wovu
    record_hash text        NOT NULL UNIQUE,
    payload     jsonb       NOT NULL,              -- kolom header -> nilai (semua teks)
    raw_line    text        NOT NULL               -- baris asli dari respons
);
