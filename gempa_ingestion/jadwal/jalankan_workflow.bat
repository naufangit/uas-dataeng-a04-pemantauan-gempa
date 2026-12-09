@echo off
setlocal enabledelayedexpansion
REM =====================================================================
REM jalankan_workflow.bat - menjalankan wf_ingestion tanpa membuka Hop GUI.
REM Dipanggil oleh Windows Task Scheduler (misalnya tiap hari jam 06:41).
REM
REM Lokasi Hop dicari otomatis sekali (hop-run.bat), lalu disimpan di
REM jadwal\hop_dir.txt. Kalau salah atau tidak ketemu, isi HOP_DIR di bawah
REM secara manual, misalnya: set "HOP_DIR=D:\apache-hop"
REM Hasil tiap run dicatat di jadwal\log_workflow.txt.
REM =====================================================================
set "PROJECT_NAME=project_UAS_A04_DatEng"
set "PROJECT_DIR=%USERPROFILE%\Desktop\gempa_uas\project_UAS_A04_DatEng"
set "HOP_DIR=%USERPROFILE%\Desktop\apache-hop-client-2.19.0\hop"

cd /d "%~dp0"

if exist "hop_dir.txt" set /p HOP_DIR=<hop_dir.txt
if defined HOP_DIR if not exist "!HOP_DIR!\hop-run.bat" set "HOP_DIR="

if not defined HOP_DIR (
  echo [%date% %time%] Mencari hop-run.bat, mohon tunggu...>> log_workflow.txt
  for %%R in ("C:\hop" "C:\apache-hop" "C:\Program Files\hop" "%USERPROFILE%\hop" "%USERPROFILE%\Desktop\hop") do (
    if not defined HOP_DIR if exist "%%~R\hop-run.bat" set "HOP_DIR=%%~R"
  )
)
if not defined HOP_DIR (
  for %%R in ("%USERPROFILE%\Downloads" "%USERPROFILE%\Desktop" "%USERPROFILE%\Documents" "%USERPROFILE%" "C:\Program Files" "C:\Program Files (x86)" "C:\ProgramData" "D:\" "E:\" "F:\" "C:\") do (
    if not defined HOP_DIR if exist "%%~R" (
      for /f "delims=" %%F in ('where /r "%%~R" hop-run.bat 2^>nul') do (
        if not defined HOP_DIR set "HOP_DIR=%%~dpF"
      )
    )
  )
  if defined HOP_DIR if "!HOP_DIR:~-1!"=="\" set "HOP_DIR=!HOP_DIR:~0,-1!"
)
if not defined HOP_DIR (
  echo [%date% %time%] GAGAL: hop-run.bat tidak ditemukan. Isi HOP_DIR di jalankan_workflow.bat.>> log_workflow.txt
  exit /b 2
)
>hop_dir.txt echo !HOP_DIR!

if not exist "%PROJECT_DIR%\workflow\wf_ingestion.hwf" (
  echo [%date% %time%] GAGAL: file workflow tidak ada di %PROJECT_DIR%\workflow>> log_workflow.txt
  exit /b 3
)

echo.>> log_workflow.txt
echo [%date% %time%] MULAI wf_ingestion (Hop: !HOP_DIR!)>> log_workflow.txt
call "!HOP_DIR!\hop-run.bat" --project "%PROJECT_NAME%" --runconfig local --file "%PROJECT_DIR%\workflow\wf_ingestion.hwf" --level Basic >> log_workflow.txt 2>&1
set "KODE=!ERRORLEVEL!"
echo [%date% %time%] SELESAI, kode keluar !KODE! (0 = sukses, selain 0 = gagal)>> log_workflow.txt
exit /b !KODE!
