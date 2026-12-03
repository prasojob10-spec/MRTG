@echo off
title Push Update ke GitHub - Cacti MRTG Checker
cd /d "%~dp0"

echo ============================================================
echo        PUSH UPDATE KODE KE REPOSITORI GITHUB
echo ============================================================
echo.

git status --short
echo.

set /p COMMIT_MSG="Masukkan catatan perubahan (kosongkan untuk pesan otomatis): "
if "%COMMIT_MSG%"=="" (
    set COMMIT_MSG=Update aplikasi Cacti MRTG Graph Checker
)

git add .
git commit -m "%COMMIT_MSG%"
git push -u origin main

if %errorlevel% equ 0 (
    echo.
    echo [SUKSES] Perubahan berhasil dikirim ke GitHub!
    echo Saat dibuka di PC Database, aplikasi otomatis menarik versi terbaru ini.
) else (
    echo.
    echo [GAGAL] Terjadi kendala saat push ke GitHub. Periksa koneksi atau remote origin.
)
echo.
pause
