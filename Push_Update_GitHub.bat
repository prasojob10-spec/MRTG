@echo off
title Push Update ke GitHub - Cacti MRTG Checker
cd /d "%~dp0"

echo ============================================================
echo        MEMBUAT ULANG BUNDLE ZIP ^& PUSH KE GITHUB
echo ============================================================
echo.

python "%~dp0build_bundle.py"
if %errorlevel% neq 0 (
    echo [GAGAL] Gagal membuat mrtg_bundle.zip.
    pause
    exit /b 1
)

echo.
git status --short
echo.

set /p COMMIT_MSG="Masukkan catatan perubahan (kosongkan untuk pesan otomatis): "
if "%COMMIT_MSG%"=="" (
    set COMMIT_MSG=Update paket mrtg_bundle.zip Cacti MRTG Checker
)

git add .
git commit -m "%COMMIT_MSG%"
git push -u origin main

if %errorlevel% equ 0 (
    echo.
    echo [SUKSES] mrtg_bundle.zip terbaru berhasil dikirim ke GitHub!
    echo Saat dibuka di PC Database, aplikasi otomatis memuat versi terbaru ini ke memori sementara.
) else (
    echo.
    echo [GAGAL] Terjadi kendala saat push ke GitHub. Periksa koneksi atau remote origin.
)
echo.
pause
