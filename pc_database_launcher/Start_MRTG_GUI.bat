@echo off
title Cacti MRTG Graph Checker - PC Database Launcher
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python tidak ditemukan di PATH Windows PC ini.
    echo Pastikan Python 3.10+ sudah terpasang dan opsi "Add Python to PATH" dicentang.
    pause
    exit /b 1
)

python "%~dp0launcher.py"
if %errorlevel% neq 0 (
    echo.
    echo [!] Aplikasi berhenti dengan kode error %errorlevel%.
    pause
)
