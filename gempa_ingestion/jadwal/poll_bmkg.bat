@echo off
REM =====================================================================
REM poll_bmkg.bat - mengambil 3 file BMKG sekali, lalu keluar.
REM Dijadwalkan lebih sering (tiap 1 jam) karena BMKG hanya menyimpan
REM kejadian terbaru. File ini berada di gempa_ingestion\jadwal.
REM Bila "python" tidak dikenali Task Scheduler, ganti dengan path lengkap,
REM misalnya C:\Users\User\AppData\Local\Programs\Python\Python313\python.exe
REM =====================================================================
set "PYTHON=python"

cd /d "%~dp0.."
echo [%date% %time%] poll BMKG>> jadwal\log_poll_bmkg.txt
"%PYTHON%" scripts\poll_bmkg.py --once >> jadwal\log_poll_bmkg.txt 2>&1
exit /b %ERRORLEVEL%
