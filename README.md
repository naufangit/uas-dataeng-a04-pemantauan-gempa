# Pemantauan Gempa Indonesia — Konsistensi Katalog Antar-Lembaga

UAS Data Engineering (SIM124723), Kelas A, **Kelompok A04** — Fakultas Ilmu Komputer, UPN "Veteran" Jakarta.

Pipeline yang mengintegrasikan katalog gempa **BMKG, USGS, EMSC, GFZ** beserta batas wilayah (geoBoundaries) dan sesar aktif (GEM) melalui **Python + Apache Hop 2.19** ke **PostgreSQL 18 + PostGIS 3.6**, lalu menjawab tiga pertanyaan:

- **Q1** Berapa gempa M ≥ 5,0 per bulan dan per provinsi?
- **Q2** Berapa selisih magnitudo, waktu, dan lokasi antar-lembaga untuk gempa yang sama?
- **Q3** Berapa persen gempa M ≥ 5,0 yang tercatat di lebih dari satu lembaga?

## Ringkasan hasil (run 9 Des 2026)

| Ukuran | Hasil | Bukti |
|---|---|---|
| Catatan gempa terintegrasi | 328 catatan dari 4 lembaga → ±132 gempa unik | EV-17 |
| Pasangan lintas-lembaga | 331 pasangan, 0 pelanggaran ambang 60 s / 100 km | EV-14 |
| Rekonsiliasi antar-lapisan | 10/10 LULUS | EV-08 |
| Rekonsiliasi KPI | 5/5 LULUS | EV-09 |
| Uji akses peran konsumen | 7/7 LULUS (2 diizinkan, 5 ditolak) | EV-11 |
| Uji negatif DQ | 4/4 terdeteksi, 0 sisa setelah rollback | EV-10 |
| Kegagalan terkontrol + pemulihan | Watermark tetap, pulih tanpa data ganda | EV-03, EV-04 |
| Idempotensi | 16 objek, 0 berubah setelah run ulang | EV-07 |
| SLO keberhasilan run ≥ 95% | Belum terpenuhi untuk USGS/EMSC/GFZ (insiden jaringan) | EV-13 |

Detail lengkap: **[bukti/RINGKASAN_UJI.md](bukti/RINGKASAN_UJI.md)** · Indeks bukti: **[bukti/README.md](bukti/README.md)**

![Dashboard](bukti/screenshot/dash_kpi.png)

## Struktur

| Folder | Isi |
|---|---|
| `gempa_ingestion/` | Ingestion Python (`ingestion/ingest.py`, `scripts/poll_bmkg.py`, `scripts/load_referensi.py`), SQL bootstrap dan uji (`sql/`), dashboard (`dashboard/`), jadwal (`jadwal/`) |
| `project_UAS_A04_DatEng/` | Project Apache Hop: 17 pipeline `.hpl`, workflow `wf_referensi.hwf` dan `wf_ingestion.hwf` |
| `setup/` | `SETUP_SEMUA.bat` (setup penuh), `KUMPULKAN_BUKTI.bat` (uji penerimaan + bukti), `00_diag.bat` (diagnosis lingkungan) |
| [`bukti/`](bukti/) | Evidence EV-01..EV-18: [ringkasan hasil uji](bukti/RINGKASAN_UJI.md), [Data and Evidence Workbook](bukti/Data_Evidence_Workbook_A04.xlsx), `bukti.json`, `csv/` (49 tabel), `log/`, `screenshot/`, `sampel_data_raw/` — [indeks](bukti/README.md) |
| [`docs/`](docs/) | Laporan akhir, slide presentasi, naskah presentasi, cheatsheet defense, video penjelasan 6 aspek, panduan fitur dashboard |

## Menjalankan dari awal

1. Pasang PostgreSQL 18 + PostGIS, Python ≥ 3.10, Apache Hop 2.19.
2. `pip install -r gempa_ingestion/requirements.txt`
3. Salin `gempa_ingestion/.env.example` menjadi `.env`, isi kredensial PostgreSQL.
4. Jalankan `setup\SETUP_SEMUA.bat` (urutan SQL: `01_init` → `05_skema_hop` → `20_postgis_referensi` → `10_kpi_views` → `30_ops_sli` → `40_keamanan`).
5. Di Hop GUI pilih project `project_UAS_A04_DatEng`, sesuaikan variabel `GEMPA_INGESTION_DIR` dan **isi password koneksi `gempa_db`** (sengaja dikosongkan di repository).
6. Jalankan `wf_referensi.hwf` sekali, lalu `wf_ingestion.hwf` (atau `gempa_ingestion\jadwal\jalankan_workflow.bat`).
7. Verifikasi: `SELECT * FROM ops.v_rekonsiliasi_lapisan;` → 10 baris `LULUS`. Dashboard: `gempa_ingestion/dashboard/output/dashboard_gempa.html`.
8. Bukti ulang: `setup\KUMPULKAN_BUKTI.bat` (menulis `setup/bukti/bukti.json` dan log).

## Runbook singkat

| Gejala | Tindakan |
|---|---|
| Workflow Abort setelah Shell | Cek `ops.run_manifest` (kolom `error`), periksa internet, jalankan ulang. Watermark tidak maju saat gagal. |
| Jeda run > 3 hari | `python ingestion\ingest.py run usgs --start YYYY-MM-DD`, lalu jalankan workflow |
| Rekonsiliasi GAGAL | Jalankan ulang workflow; periksa pipeline tahap terkait |
| Dashboard tidak berubah | `gempa_ingestion\jadwal\buat_dashboard.bat` |

## Keamanan

- `.env` dan `data_raw/` tidak di-commit. Password koneksi Hop dikosongkan.
- Konsumen memakai peran `gempa_pembaca` (SELECT hanya pada view `mart.v_*`), lihat `sql/40_keamanan.sql`.

## Atribusi data

Sumber: BMKG (data.bmkg.go.id) · USGS Earthquake Catalog (domain publik) · EMSC (CC BY 4.0) · GFZ GEOFON · geoBoundaries (CC BY 4.0) · GEM Global Active Faults (CC BY-SA 4.0). Proyek akademik non-komersial; pemakaian di luar perkuliahan memerlukan izin tertulis BMKG.

## Anggota

Ahmad Rifqi Abduh Falah (2310512091) · Achmad Rama Firgiawan (2310512092) · Naufan Fardan Nurhuda (2310512112) · Nadia Putri Gindo (2210512116)
