# Proyek Pemantauan Gempa (UAS Data Engineering A04) — setup di laptop ini

Status 9 Des 2026: setup lengkap sukses, 10/10 cek rekonsiliasi LULUS.

## Isi folder
- `gempa_ingestion/` : Python ingestion (BMKG, USGS, EMSC, GFZ), data referensi, SQL, dashboard.
- `project_UAS_A04_DatEng/` : project Apache Hop (staging, DQ, dim, mart, workflow).
- `setup/` : skrip setup (`SETUP_SEMUA.bat`, `setup_gempa.py`) dan log di `setup/logs/`.

## Komponen di laptop
- PostgreSQL 18 + PostGIS 3.6, database `gempa_projek_uas` (dibuat ulang bersih).
  Database lama tidak dihapus, hanya diganti nama menjadi `gempa_projek_uas_lama_20261209`.
- DBeaver: koneksi `postgres` (localhost:5432) yang sudah ada; buka Databases > gempa_projek_uas.
- Apache Hop 2.19.0 (`Desktop\apache-hop-client-2.19.0`), project `project_UAS_A04_DatEng`
  sudah terdaftar. Variabel project `GEMPA_INGESTION_DIR` menunjuk ke folder `gempa_ingestion`.
- Python 3.14 (psycopg2, folium, truststore sudah terpasang).

## Urutan skema SQL (database baru)
`01_init.sql` -> `05_skema_hop.sql` -> `20_postgis_referensi.sql` -> `10_kpi_views.sql` -> `30_ops_sli.sql`

## Menjalankan
- Hop GUI: buka `hop-gui.bat`, pilih project `project_UAS_A04_DatEng`, jalankan
  `workflow/wf_referensi.hwf` (sekali) lalu `workflow/wf_ingestion.hwf` (berulang).
- Tanpa GUI: `gempa_ingestion\jadwal\jalankan_workflow.bat` (bisa dijadwalkan di Task Scheduler).
- Dashboard: `gempa_ingestion\dashboard\output\dashboard_gempa.html` (dibuat ulang tiap wf_ingestion).
- Peta dasar terang memakai Esri Light Gray Canvas (tanpa API key). CARTO kini mewajibkan API key; jika ingin
  lapisan Carto, isi `CARTO_API_KEY=` di `.env` dengan key gratis dari carto.com/basemaps/apikey.
- Peta: filter **Dicatat oleh** (semua / >=2 / >=3 / 4 lembaga / hanya 1), lencana "Terkonfirmasi N lembaga"
  di popup, dan daftar catatan lembaga lain beserta selisih magnitudo, waktu, jarak, kedalaman. Aturan gempa sama
  (<=60 detik dan <=100 km) tertulis di legenda; nilainya mengikuti `mart/fact_pasangan_kejadian.hpl`.
- Klik satu titik gempa = mode fokus: peta hanya menampilkan catatan itu dan catatan lembaga lain yang dianggap
  gempa sama (dengan garis penghubung dan jaraknya); detail di panel kanan. Kembali: tombol "Tampilkan semua gempa"
  atau Esc.
- Buat ulang dashboard saja (tanpa ambil data): `gempa_ingestion\jadwal\buat_dashboard.bat`.
- Ulang setup penuh: `setup\SETUP_SEMUA.bat` (aman diulang; data raw tidak dobel).

## Perubahan dari zip asli
1. `sql/05_skema_hop.sql` (baru): DDL skema util, stg, dq, dim, mart + aturan DQ01-DQ10.
   Sebelumnya tabel-tabel ini tidak punya file SQL; diambil dari dump database kelompok.
2. `sql/20_postgis_referensi.sql`: `DROP VIEW mart.v_peta_gempa` diberi `CASCADE`
   (tanpa itu gagal bila 30_ops_sli.sql sudah pernah dijalankan).
3. Workflow Hop: path `C:\Users\User\Desktop\gempa_ingestion` diganti `${GEMPA_INGESTION_DIR}`.
4. `metadata/rdbms/gempa_db.json`: hostname `localhost` dan password PostgreSQL laptop ini.
5. `jadwal/jalankan_workflow.bat`: PROJECT_DIR dan HOP_DIR disesuaikan dengan laptop ini.

## Catatan
- `referensi/penduduk_provinsi.csv` masih kosong (kolom penduduk_ribu). Isi dari BPS lalu jalankan
  `python scripts\load_referensi.py penduduk` dan wf_referensi agar kolom penduduk di dashboard terisi.
- Run ingestion pertama memakai `--start 2026-11-01`; run berikutnya inkremental lewat watermark.
