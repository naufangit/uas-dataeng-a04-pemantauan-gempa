@echo off
REM ===================================================================
REM KUMPULKAN_BUKTI.bat - uji penerimaan + bukti untuk laporan UAS (A04)
REM   - uji hak akses (peran gempa_pembaca), uji negatif DQ (di-rollback)
REM   - kegagalan terkontrol USGS (URL salah) lalu pemulihan lewat wf_ingestion
REM   - uji idempoten (wf_ingestion dijalankan 2 kali)
REM   - ekspor KPI, DQ, rekonsiliasi, run manifest, kamus data ke bukti\bukti.json
REM Waktu: sekitar 5-15 menit (Hop dijalankan dua kali). Butuh internet.
REM ===================================================================
cd /d "%~dp0"
if not exist bukti mkdir bukti
echo Mengumpulkan bukti, mohon tunggu (5-15 menit)...
python -I "%~dp0kumpulkan_bukti.py" > "%~dp0bukti\log_kumpulkan_bukti.txt" 2>&1
if errorlevel 1 (
  echo GAGAL. Lihat setup\bukti\log_kumpulkan_bukti.txt
) else (
  echo SELESAI. Bukti ada di setup\bukti\
)
echo.
echo Tekan tombol apa saja untuk menutup jendela ini.
pause >nul
