@echo off
cd /d "%~dp0"
echo Membuat dashboard gempa...
python dashboard\buat_peta.py > dashboard\output\log_peta.txt 2>&1
type dashboard\output\log_peta.txt
if errorlevel 1 (echo GAGAL, lihat pesan di atas) else (start "" "%~dp0dashboard\output\dashboard_gempa.html")
echo.
echo Selesai. Tekan tombol apa saja untuk menutup.
pause >nul
