# Ringkasan Hasil Uji dan Bukti

Semua angka di halaman ini diambil langsung dari [`bukti.json`](bukti.json), yaitu ekspor hasil `setup/kumpulkan_bukti.py` pada **9 Des 2026 10:57–11:08 WIB**. Versi tabel yang dapat dihitung ulang ada di [`Data_Evidence_Workbook_A04.xlsx`](Data_Evidence_Workbook_A04.xlsx); versi CSV ada di [`csv/`](csv/).

**Angka kunci:** 328 catatan → ±132 gempa unik · 331 pasangan lintas-lembaga · magnitudo terbesar 7.2 · data 2026-11-02 s.d. 2026-12-09 · rekonsiliasi 10/10 LULUS · uji akses 7/7 LULUS.

## Daftar isi

1. [Rekonsiliasi antar-lapisan (EV-08)](#1-rekonsiliasi-antar-lapisan-ev-08)
2. [Rekonsiliasi KPI (EV-09)](#2-rekonsiliasi-kpi-ev-09)
3. [Uji keamanan / otorisasi (EV-11)](#3-uji-keamanan--otorisasi-ev-11)
4. [Uji negatif kualitas data (EV-10)](#4-uji-negatif-kualitas-data-ev-10)
5. [Kegagalan terkontrol dan pemulihan (EV-03, EV-04)](#5-kegagalan-terkontrol-dan-pemulihan-ev-03-ev-04)
6. [Idempotensi dan insiden jaringan (EV-05, EV-07)](#6-idempotensi-dan-insiden-jaringan-ev-05-ev-07)
7. [Kepatuhan aturan pencocokan (EV-14)](#7-kepatuhan-aturan-pencocokan-ev-14)
8. [SLI/SLO (EV-13)](#8-slislo-ev-13)
9. [Hasil analitis Q1–Q3 (EV-17)](#9-hasil-analitis-q1q3-ev-17)

## 1. Rekonsiliasi antar-lapisan (EV-08)

Query: `SELECT * FROM ops.v_rekonsiliasi_lapisan;`

| cek | kiri | kanan | hasil |
|---|---|---|---|
| R1 raw.bmkg_event = stg.bmkg_event | 58 | 58 | LULUS |
| R2 raw.usgs_event = stg.usgs_event | 93 | 93 | LULUS |
| R3 raw.emsc_event = stg.emsc_event | 94 | 94 | LULUS |
| R4 raw.gfz_event = stg.gfz_event | 91 | 91 | LULUS |
| R5 stg.event_all = dq.event_clean + dq.quarantine | 328 | 328 | LULUS |
| R6 dq.event_clean = mart.fact_gempa | 328 | 328 | LULUS |
| R7 mart.fact_gempa = mart.fact_gempa_lokasi | 328 | 328 | LULUS |
| R8 mart.fact_gempa = mart.v_peta_gempa | 328 | 328 | LULUS |
| R9 fact_gempa tanpa pasangan dimensi (harus 0) | 0 | 0 | LULUS |
| R10 run ingestion tidak cocok rekonsiliasi (harus 0) | 0 | 0 | LULUS |

## 2. Rekonsiliasi KPI (EV-09)

| cek | kiri | kanan |
|---|---|---|
| K1 jumlah pasangan di KPI selisih = fact_pasangan_kejadian | 331.0 | 331 |
| K2 jumlah catatan di ringkasan = fact_gempa | 328.0 | 328 |
| K3 total catatan bulanan = fact_gempa | 328.0 | 328 |
| K4 catatan M>=5 bulanan (4 lembaga) = fact_gempa is_m5_plus | 121.0 | 121 |
| K5 jumlah pasangan langsung = sum(n_lembaga_mencatat-1)/2 | 331.0 | 331 |

## 3. Uji keamanan / otorisasi (EV-11)

Dijalankan sebagai peran `gempa_pembaca` dengan `SET LOCAL ROLE` di dalam transaksi yang di-rollback. Definisi peran: [`gempa_ingestion/sql/40_keamanan.sql`](../gempa_ingestion/sql/40_keamanan.sql).

| uji | harapan | observasi | status | pesan |
|---|---|---|---|---|
| A1 baca view konsumen mart.v_kpi_ringkasan | DIIZINKAN | DIIZINKAN | LULUS |  |
| A2 baca view peta mart.v_peta_gempa | DIIZINKAN | DIIZINKAN | LULUS |  |
| A3 baca tabel raw.usgs_event | DITOLAK | DITOLAK | LULUS | permission denied for schema raw |
| A4 baca tabel ops.run_manifest | DITOLAK | DITOLAK | LULUS | permission denied for schema ops |
| A5 baca tabel fakta langsung mart.fact_gempa | DITOLAK | DITOLAK | LULUS | permission denied for table fact_gempa |
| A6 ubah data mart.fact_gempa | DITOLAK | DITOLAK | LULUS | permission denied for table fact_gempa |
| A7 tulis ke raw.bmkg_event | DITOLAK | DITOLAK | LULUS | permission denied for schema raw |

Hak akses peran (hanya SELECT pada 10 view `mart.v_*`):

| table_schema | table_name | privilege_type |
|---|---|---|
| mart | v_kpi_bulanan | SELECT |
| mart | v_kpi_provinsi | SELECT |
| mart | v_kpi_q1_m5_per_bulan | SELECT |
| mart | v_kpi_q1_selisih_pasangan | SELECT |
| mart | v_kpi_q2_cakupan | SELECT |
| mart | v_kpi_q3_frekuensi_wilayah | SELECT |
| mart | v_kpi_q3_inkonsistensi_wilayah | SELECT |
| mart | v_kpi_ringkasan | SELECT |
| mart | v_kpi_sesar | SELECT |
| mart | v_peta_gempa | SELECT |

## 4. Uji negatif kualitas data (EV-10)

Empat baris rusak disisipkan ke staging, diperiksa lewat `dq.v_event_checked`, lalu di-rollback (sisa setelah rollback: **0** baris).

| kasus | harapan | dq_error_codes | dq_warn_codes |
|---|---|---|---|
| N1 magnitudo 15 dan di luar kotak studi | DQ03, DQ06 | DQ03,DQ06 |  |
| N2 waktu 2 hari di masa depan | DQ02 | DQ02 |  |
| N3 kedalaman 900 km | DQ05 | DQ05 |  |
| N4 jenis magnitudo kosong (peringatan saja) | WARN DQ09 |  | DQ09 |

Aturan DQ yang berlaku:

| rule_code | rule_name | severity | deskripsi |
|---|---|---|---|
| DQ01 | Waktu kejadian wajib ada | ERROR | event_time_utc tidak boleh kosong |
| DQ02 | Waktu tidak di masa depan | ERROR | event_time_utc tidak boleh lebih dari 1 jam setelah waktu sekarang |
| DQ03 | Magnitudo wajib ada dan 0 sampai 10 | ERROR | magnitude tidak kosong dan berada pada rentang 0 sampai 10 |
| DQ04 | Koordinat wajib ada dan valid | ERROR | lintang -90 sampai 90 dan bujur -180 sampai 180 |
| DQ05 | Kedalaman pada rentang wajar | ERROR | depth_km bila terisi harus -5 sampai 800 km |
| DQ06 | Di dalam wilayah studi | ERROR | lintang -11 sampai 6 dan bujur 94 sampai 142 |
| DQ07 | Kunci kejadian ada dan unik | ERROR | event_id tidak kosong dan tidak ganda per lembaga |
| DQ08 | Lokasi menyebut negara lain | WARN | teks lokasi menyebut Filipina, Malaysia, Timor Leste, PNG, atau Australia |
| DQ09 | Jenis magnitudo tidak tersedia | WARN | mag_type kosong (BMKG memang tidak menyediakannya) |
| DQ10 | Kedalaman tidak tersedia | WARN | depth_km kosong |

## 5. Kegagalan terkontrol dan pemulihan (EV-03, EV-04)

Ingestion USGS dijalankan dengan URL yang sengaja salah (kode keluar **1**), lalu `wf_ingestion` dijalankan normal (kode keluar **0**, 373.4 s). Log: [`log/log_4_gagal_terkontrol.txt`](log/log_4_gagal_terkontrol.txt), [`log/log_5_pemulihan_wf_run1.txt`](log/log_5_pemulihan_wf_run1.txt).

Run gagal:

| run_id | source | status | mulai_wib | rows_fetched | rows_inserted | error |
|---|---|---|---|---|---|---|
| 0cd851c817f5 | usgs | failed | 2026-12-09 10:57:01.763703 |  |  | JSONDecodeError: Expecting value: line 1 column 1 (char 0) |

Watermark USGS sebelum dan sesudah gagal (tidak bergerak):

| source | last_event_time |
|---|---|
| usgs | 2026-12-09 03:10:09.559000+07:00 |
| usgs | 2026-12-09 03:10:09.559000+07:00 |

`raw.usgs_event` setelah gagal: **93** baris (tidak berubah). Run pemulihan (jendela = watermark − 3 hari, 0 baris ganda):

| run_id | source | status | mulai_wib | window_start | rows_fetched | rows_inserted | rows_duplicate | reconciled |
|---|---|---|---|---|---|---|---|---|
| 2714abfafefe | usgs | success | 2026-12-09 11:02:11.835899 | 2026-12-06 03:10:09.559000+07:00 | 8 | 0 | 8 | True |

![Log kegagalan dan pemulihan](screenshot/log_gagal_pulih.png)

## 6. Idempotensi dan insiden jaringan (EV-05, EV-07)

Run kedua terhenti di **Abort workflow** karena koneksi internet laptop terputus (kode keluar 1); lapisan hilir tidak berubah. Log: [`log/log_6_idempoten_wf_run2.txt`](log/log_6_idempoten_wf_run2.txt).

| lapisan | awal | setelah_run1 | setelah_run2 | selisih |
|---|---|---|---|---|
| raw.bmkg_event | 58 | 58 | 58 | 0 |
| raw.usgs_event | 93 | 93 | 93 | 0 |
| raw.emsc_event | 94 | 94 | 94 | 0 |
| raw.gfz_event | 91 | 91 | 91 | 0 |
| stg.event_all | 328 | 328 | 328 | 0 |
| dq.event_clean | 328 | 328 | 328 | 0 |
| dq.quarantine | 0 | 0 | 0 | 0 |
| dim.dim_sumber | 4 | 4 | 4 | 0 |
| dim.dim_waktu | 4018 | 4018 | 4018 | 0 |
| dim.dim_wilayah | 817 | 817 | 817 | 0 |
| dim.dim_wilayah_admin | 519 | 519 | 519 | 0 |
| mart.fact_gempa | 328 | 328 | 328 | 0 |
| mart.fact_pasangan_kejadian | 331 | 331 | 331 | 0 |
| mart.fact_gempa_lokasi | 328 | 328 | 328 | 0 |
| stg.batas_wilayah | 553 | 553 | 553 | 0 |
| stg.sesar | 265 | 265 | 265 | 0 |

**Objek berbeda: 0** dari 16.

![Log insiden jaringan](screenshot/log_insiden.png)

## 7. Kepatuhan aturan pencocokan (EV-14)

Aturan: dua catatan dari lembaga berbeda dianggap satu gempa bila selisih waktu ≤ 60 detik **dan** jarak ≤ 100 km, dengan pasangan terbaik timbal balik.

| lewat_60_detik | lewat_100_km | dipasangkan_ganda | maks_selisih_detik | maks_jarak_km | median_detik | p95_detik | median_km | p95_km |
|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 11.1 | 63.1 | 1.13 | 4.89 | 11.4 | 30.3 |

Sensitivitas ambang:

| ambang_detik | ambang_km | jumlah_pasangan |
|---|---|---|
| 30 | 50 | 325 |
| 30 | 100 | 331 |
| 30 | 150 | 331 |
| 60 | 50 | 325 |
| 60 | 100 | 331 |
| 60 | 150 | 331 |
| 120 | 50 | 325 |
| 120 | 100 | 331 |
| 120 | 150 | 331 |

## 8. SLI/SLO (EV-13)

| source | sukses_terakhir | jam_sejak_sukses | slo_24_jam |
|---|---|---|---|
| bmkg | 2026-12-09 11:08:11.994686+07:00 | 0.0 | MEMENUHI |
| emsc | 2026-12-09 11:05:23.708627+07:00 | 0.1 | MEMENUHI |
| gfz | 2026-12-09 11:05:45.470700+07:00 | 0.1 | MEMENUHI |
| usgs | 2026-12-09 11:05:01.263093+07:00 | 0.1 | MEMENUHI |

| source | jumlah_run | run_sukses | run_gagal | persen_sukses | slo_95_persen |
|---|---|---|---|---|---|
| bmkg | 4 | 4 | 0 | 100.0 | MEMENUHI |
| emsc | 4 | 3 | 1 | 75.0 | TIDAK MEMENUHI |
| gfz | 4 | 3 | 1 | 75.0 | TIDAK MEMENUHI |
| usgs | 5 | 3 | 2 | 60.0 | TIDAK MEMENUHI |

SLO keberhasilan run (≥ 95%) **belum terpenuhi** untuk USGS, EMSC, dan GFZ: ketiganya terkena insiden jaringan nyata, dan USGS juga menjalani kegagalan terkontrol (uji). Hal ini dilaporkan apa adanya di laporan Bab 8.2.

Ringkasan run manifest:

| source | status | jumlah_run | fetched | inserted | duplicate | rata_durasi_detik | run_pertama | run_terakhir |
|---|---|---|---|---|---|---|---|---|
| bmkg | success | 4 | 62 | 58 | 4 | 0.0 | 2026-12-09 09:56:12.093026 | 2026-12-09 11:08:11.985770 |
| emsc | failed | 1 |  |  |  | 15.0 | 2026-12-09 11:08:27.052497 | 2026-12-09 11:08:27.052497 |
| emsc | success | 3 | 110 | 94 | 16 | 9.3 | 2026-12-09 09:56:16.203648 | 2026-12-09 11:05:01.264632 |
| gfz | failed | 1 |  |  |  | 15.0 | 2026-12-09 11:08:42.061161 | 2026-12-09 11:08:42.061161 |
| gfz | success | 3 | 107 | 91 | 16 | 8.5 | 2026-12-09 09:56:20.176010 | 2026-12-09 11:05:23.712820 |
| ref_penduduk | success | 2 | 0 | 0 | 0 | 0.0 | 2026-12-09 09:56:59.260958 | 2026-12-09 09:57:47.459201 |
| ref_sesar | success | 2 | 530 | 265 | 265 | 7.3 | 2026-12-09 09:56:52.252813 | 2026-12-09 09:57:39.768729 |
| ref_wilayah_adm1 | success | 2 | 68 | 34 | 34 | 9.8 | 2026-12-09 09:56:24.574482 | 2026-12-09 09:57:24.124226 |
| ref_wilayah_adm2 | success | 2 | 1038 | 519 | 519 | 11.7 | 2026-12-09 09:56:38.888596 | 2026-12-09 09:57:29.528301 |
| usgs | failed | 2 |  |  |  | 92.2 | 2026-12-09 10:57:01.763703 | 2026-12-09 11:08:11.998450 |
| usgs | success | 3 | 109 | 93 | 16 | 58.3 | 2026-12-09 09:56:12.221675 | 2026-12-09 11:02:11.835899 |

## 9. Hasil analitis Q1–Q3 (EV-17)

**Q1: gempa M ≥ 5,0 per bulan**

| tahun_bulan | perkiraan_gempa_m5 | catatan_bmkg | catatan_usgs | catatan_emsc | catatan_gfz |
|---|---|---|---|---|---|
| 2026-11 | 25.0 | 19 | 24 | 25 | 25 |
| 2026-12 | 7.0 | 7 | 7 | 7 | 7 |

**Q1: per provinsi (10 teratas)**

| provinsi | perkiraan_jumlah_gempa | perkiraan_gempa_m5_plus | perkiraan_gempa_di_darat | magnitudo_terbesar | penduduk_ribu |
|---|---|---|---|---|---|
| Maluku | 31.7 | 8.5 | 3.9 | 7.2 |  |
| Sulawesi Utara | 28.0 | 10.9 | 1.0 | 5.4 |  |
| Nusa Tenggara Timur | 21.0 | 4.0 | 2.0 | 5.8 |  |
| Maluku Utara | 10.0 | 1.0 | 0.7 | 5.2 |  |
| Nusa Tenggara Barat | 10.0 | 2.0 | 1.3 | 5.6 |  |
| Papua | 6.0 | 0.5 | 3.7 | 5.3 |  |
| Sulawesi Tenggara | 4.0 | 0.0 | 1.0 | 4.53 |  |
| Sulawesi Tengah | 3.9 | 2.0 | 1.0 | 5.5 |  |
| Aceh | 3.0 | 0.0 | 1.0 | 4.73 |  |
| Papua Barat | 2.3 | 1.0 | 0.0 | 5.3 |  |

**Q2: selisih antar-lembaga untuk gempa yang sama**

| pasangan_lembaga | jumlah_pasangan | rata_jarak_km | rata_selisih_detik | rata_selisih_magnitudo | rata_selisih_kedalaman_km |
|---|---|---|---|---|---|
| BMKG-EMSC | 28 | 15.33 | 1.85 | 0.26 | 27.54 |
| BMKG-GFZ | 28 | 16.2 | 1.77 | 0.26 | 25.01 |
| BMKG-USGS | 28 | 17.04 | 2.03 | 0.26 | 29.05 |
| EMSC-GFZ | 79 | 10.61 | 1.79 | 0.11 | 12.84 |
| USGS-EMSC | 89 | 9.99 | 1.46 | 0.01 | 12.05 |
| USGS-GFZ | 79 | 14.65 | 1.73 | 0.11 | 11.43 |

**Q3: cakupan multi-lembaga (M ≥ 5,0)**

| lembaga | jumlah_gempa_m5 | dicatat_2_lembaga_atau_lebih | persen_2_atau_lebih | dicatat_4_lembaga | persen_4_lembaga |
|---|---|---|---|---|---|
| BMKG | 25 | 25 | 100.0 | 25 | 100.0 |
| EMSC | 27 | 27 | 100.0 | 21 | 77.8 |
| GFZ | 28 | 28 | 100.0 | 21 | 75.0 |
| USGS | 27 | 27 | 100.0 | 21 | 77.8 |

![Dashboard KPI](screenshot/dash_kpi.png)
