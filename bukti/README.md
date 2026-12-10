# Bukti (Evidence) — Kelompok A04

Folder ini memuat seluruh bukti untuk laporan UAS. Setiap klaim teknis di laporan merujuk Evidence ID (EV-xx) di bawah. Semua bukti berasal dari run di laptop pengembang pada **9 Des 2026** (setup 09:55–10:00 WIB, uji penerimaan 10:57–11:08 WIB).

**Mulai dari sini:** [`RINGKASAN_UJI.md`](RINGKASAN_UJI.md) berisi semua hasil uji dalam bentuk tabel yang bisa dibaca langsung di GitHub.

## Struktur folder

```
bukti/
├── RINGKASAN_UJI.md                  ringkasan semua hasil uji (bisa dibaca di GitHub)
├── Data_Evidence_Workbook_A04.xlsx   Data and Evidence Workbook (16 sheet + indeks)
├── bukti.json                        ekspor mentah semua query bukti (49 tabel)
├── csv/                              49 tabel yang sama dalam format CSV
├── log/                              log setup, kegagalan, pemulihan, insiden, diagnosis
├── screenshot/                       17 tangkapan layar dashboard, peta, workflow, log
└── sampel_data_raw/                  landing raw API apa adanya (BMKG, USGS, EMSC, GFZ)
```

## Evidence index

| ID | Bukti | Lokasi | Isi |
|---|---|---|---|
| EV-01 | Setup penuh | [`log/setup_semua.txt`](log/setup_semua.txt), [`log/00_diag.txt`](log/00_diag.txt) | Setup 9 Des 2026; lingkungan Python 3.14, Java 21, PostgreSQL 18.6, PostGIS 3.6.2 |
| EV-02 | Ekspor bukti | [`bukti.json`](bukti.json), [`Data_Evidence_Workbook_A04.xlsx`](Data_Evidence_Workbook_A04.xlsx), [`csv/`](csv/) | Seluruh hasil uji dan query bukti |
| EV-03 | Kegagalan terkontrol | [`log/log_4_gagal_terkontrol.txt`](log/log_4_gagal_terkontrol.txt) | USGS ke URL salah, run `0cd851c817f5`, watermark tidak bergerak |
| EV-04 | Pemulihan | [`log/log_5_pemulihan_wf_run1.txt`](log/log_5_pemulihan_wf_run1.txt) | `wf_ingestion` Success, run `2714abfafefe`, 0 baris ganda |
| EV-05 | Insiden jaringan | [`log/log_6_idempoten_wf_run2.txt`](log/log_6_idempoten_wf_run2.txt) | Internet terputus, Abort workflow, run `f81458bfb34f` |
| EV-06 | Dashboard | [`../gempa_ingestion/dashboard/output/`](../gempa_ingestion/dashboard/output/), [`screenshot/`](screenshot/) | Dashboard dan peta interaktif |
| EV-07 | Snapshot idempoten | Workbook `01_Snapshot`, [`RINGKASAN_UJI.md` §6](RINGKASAN_UJI.md#6-idempotensi-dan-insiden-jaringan-ev-05-ev-07) | Jumlah baris 16 objek, 0 berbeda |
| EV-08 | Rekonsiliasi lapisan | Workbook `02_Rekonsiliasi`, [`csv/rekonsiliasi.csv`](csv/rekonsiliasi.csv) | R1–R10, 10/10 LULUS |
| EV-09 | Rekonsiliasi KPI | Workbook `03_Rekon_KPI`, [`csv/rekonsiliasi_kpi.csv`](csv/rekonsiliasi_kpi.csv) | K1–K5 |
| EV-10 | Uji negatif DQ | Workbook `04_Uji_DQ_Negatif`, [`csv/uji_negatif_dq.csv`](csv/uji_negatif_dq.csv) | N1–N4, sisa 0 setelah rollback |
| EV-11 | Keamanan | Workbook `05_Keamanan`, [`csv/uji_keamanan.csv`](csv/uji_keamanan.csv) | A1–A7 LULUS, hak peran `gempa_pembaca` |
| EV-12 | Kualitas data | Workbook `07_DQ`, [`csv/dq_scorecard_terakhir.csv`](csv/dq_scorecard_terakhir.csv) | Aturan DQ01–DQ10, scorecard, profil sumber |
| EV-13 | Metadata run, SLI | Workbook `08_Run_Manifest`, `09_SLI_SLO`, [`csv/run_manifest.csv`](csv/run_manifest.csv) | Run manifest, watermark, SLI kesegaran dan keberhasilan |
| EV-14 | Aturan pencocokan | Workbook `10_Pencocokan`, [`csv/uji_pencocokan.csv`](csv/uji_pencocokan.csv) | 0 pelanggaran 60 s / 100 km, sensitivitas ambang |
| EV-15 | Kamus data, ukuran | Workbook `15_Ukuran`, `16_Kamus_Data`, [`csv/kamus_data.csv`](csv/kamus_data.csv) | 418 kolom, ukuran tabel |
| EV-16 | Kode | [`../project_UAS_A04_DatEng/`](../project_UAS_A04_DatEng/), [`../gempa_ingestion/`](../gempa_ingestion/) | Pipeline Hop, SQL, Python |
| EV-17 | KPI Q1–Q3 | Workbook `11_KPI_Q1`–`13_KPI_Q3`, [`RINGKASAN_UJI.md` §9](RINGKASAN_UJI.md#9-hasil-analitis-q1q3-ev-17) | Nilai KPI dan hasil analitis |
| EV-18 | Data raw | [`sampel_data_raw/`](sampel_data_raw/) | 26 file respons API asli 26 Nov dan 9 Des 2026, `manifest.jsonl` dan `state.json` BMKG |

## Bukti per aspek penilaian defense

| Aspek | Bukti utama |
|---|---|
| Functionally effective | EV-06, EV-14, EV-17 |
| Secure | EV-11, `../gempa_ingestion/sql/40_keamanan.sql` |
| Reliable | EV-03, EV-04, EV-05, EV-07, EV-08 |
| Efficient | EV-13 (durasi run), EV-15, EV-18 (ingestion inkremental) |
| Accountable / observable | EV-08, EV-09, EV-12, EV-13 |
| Flexible / adaptable | EV-16 (variabel `GEMPA_INGESTION_DIR`, metadata koneksi Hop) |

## Galeri tangkapan layar

| | |
|---|---|
| ![Arsitektur](screenshot/arsitektur.png) Arsitektur medallion | ![Model](screenshot/model.png) Model dimensional |
| ![wf_ingestion](screenshot/wf_ingestion_rapi.png) Workflow `wf_ingestion` | ![wf_referensi](screenshot/wf_referensi.png) Workflow `wf_referensi` |
| ![KPI](screenshot/dash_kpi.png) Kartu KPI dashboard | ![Ops](screenshot/dash_ops.png) Panel kesehatan pipeline |
| ![Q1Q2](screenshot/dash_q1q2.png) Panel Q1 dan Q2 | ![Q3](screenshot/dash_q3.png) Panel Q3 |
| ![Peta](screenshot/peta_awal.png) Peta, tampilan awal | ![Filter](screenshot/peta_filter1.png) Filter ≥ 2 lembaga |
| ![Fokus](screenshot/peta_fokus.png) Mode fokus gempa M 7,2 | ![Tambahan](screenshot/dash_tambahan.png) Panel tambahan |
| ![n lembaga](screenshot/grafik_nlembaga.png) Sebaran jumlah lembaga | ![Selisih](screenshot/grafik_selisih.png) Selisih antar-lembaga |
| ![Gagal-pulih](screenshot/log_gagal_pulih.png) Log gagal dan pulih | ![Insiden](screenshot/log_insiden.png) Log insiden jaringan |
| ![Peta dashboard](screenshot/dash_peta.png) Peta di dashboard | |

## Catatan

- `.env`, password PostgreSQL, dan `data_raw/` operasional tidak di-commit. `sampel_data_raw/` adalah salinan bukti.
- Data referensi geoBoundaries dan GEM (±25 MB per snapshot) tidak disertakan. Unduh ulang dengan `gempa_ingestion/scripts/load_referensi.py`.
- Waktu di log Python tercatat dalam UTC; di laporan dan workbook dikonversi ke WIB.
- Mereproduksi bukti: jalankan `setup/KUMPULKAN_BUKTI.bat` setelah setup selesai.
