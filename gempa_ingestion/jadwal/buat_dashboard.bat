@echo off
REM =====================================================================
REM buat_dashboard.bat - membuat ulang dashboard dari database saja
REM (tanpa mengambil data baru). Hasil: dashboard\output\dashboard_gempa.html
REM =====================================================================
cd /d "%~dp0.."
python dashboard\buat_peta.py
if errorlevel 1 (
  echo.
  echo GAGAL membuat dashboard. Pastikan PostgreSQL menyala dan .env benar.
) else (
  echo.
  echo SELESAI. Membuka dashboard...
  start "" "dashboard\output\dashboard_gempa.html"
)
pause
