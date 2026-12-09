@echo off
setlocal
REM ===================================================================
REM SETUP_SEMUA.bat - setup lengkap proyek gempa (Kelompok A04)
REM   1) database gempa_projek_uas + skema (raw, stg, dq, dim, mart, ops, util)
REM   2) ingestion Python (BMKG, USGS, EMSC, GFZ) + data referensi
REM   3) daftarkan project ke Apache Hop, jalankan wf_referensi dan wf_ingestion
REM   4) verifikasi rekonsiliasi antar-lapisan
REM Log lengkap: setup\logs\setup_semua.txt
REM ===================================================================
cd /d "%~dp0"
if not exist logs mkdir logs
set "LOG=%~dp0logs\setup_semua.txt"
> "%LOG%" echo === SETUP mulai %date% %time%
for %%L in (db ingest hop verify) do (
  echo.
  echo [%%L] berjalan... ^(langkah hop bisa 3-8 menit^)
  >>"%LOG%" echo.
  >>"%LOG%" echo ================= LANGKAH %%L =================
  python -I "%~dp0setup_gempa.py" %%L >>"%LOG%" 2>&1
  if errorlevel 1 (
    >>"%LOG%" echo === GAGAL di langkah %%L
    echo GAGAL di langkah %%L. Lihat %LOG%
    goto :akhir
  )
  echo [%%L] OK
)
>>"%LOG%" echo === SEMUA LANGKAH SUKSES %date% %time%
echo.
echo SEMUA LANGKAH SUKSES.
:akhir
echo.
echo Tekan tombol apa saja untuk menutup jendela ini.
pause >nul
