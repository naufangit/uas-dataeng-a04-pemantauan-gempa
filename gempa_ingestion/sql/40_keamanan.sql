-- =====================================================================
-- 40_keamanan.sql  -  Hak akses minimum (least privilege) untuk konsumen
-- Aman dijalankan berulang.
--
-- Klasifikasi data proyek ini: PUBLIK (katalog gempa terbuka, batas wilayah,
-- sesar aktif). Tidak ada data pribadi, jadi masking tidak diperlukan.
-- Yang dilindungi: lapisan raw/stg/dq/ops (jejak teknis dan URL permintaan)
-- dan hak tulis ke semua lapisan.
--
-- Peran gempa_pembaca = konsumen dashboard/analis:
--   boleh   : SELECT pada view mart.v_* (protected view)
--   dilarang: membaca tabel raw/stg/dq/ops, menulis ke tabel mana pun
-- Peran dibuat NOLOGIN (tanpa password); diuji dengan SET ROLE dari akun admin.
-- =====================================================================
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gempa_pembaca') THEN
        CREATE ROLE gempa_pembaca NOLOGIN;
    END IF;
END $$;

REVOKE ALL ON ALL TABLES IN SCHEMA raw, stg, dq, dim, mart, ops FROM gempa_pembaca;
REVOKE ALL ON SCHEMA raw, stg, dq, dim, ops FROM gempa_pembaca;
GRANT USAGE ON SCHEMA mart TO gempa_pembaca;

DO $$
DECLARE v record;
BEGIN
    FOR v IN SELECT table_name FROM information_schema.views
             WHERE table_schema = 'mart' AND table_name LIKE 'v\_%'
    LOOP
        EXECUTE format('GRANT SELECT ON mart.%I TO gempa_pembaca', v.table_name);
    END LOOP;
END $$;
