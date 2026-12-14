@echo off
chcp 65001 >nul
title H3C ZTP 系统停止脚本

cd /d "%~dp0"

echo ========================================
echo           ZTP系统停止脚本
echo ========================================
echo.

echo [1/2] 停止HTTP文件服务器...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python' -and $_.CommandLine -match 'http_server\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1
if errorlevel 1 (
    echo 未找到运行中的HTTP服务器进程
) else (
    echo HTTP服务器已停止
)

echo.
echo [2/2] 停止ZTP管理工具...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python' -and $_.CommandLine -match 'ztp_integrated_tool\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1
if errorlevel 1 (
    echo 未找到运行中的ZTP管理工具进程
) else (
    echo ZTP管理工具已停止
)

echo.
echo ========================================
echo           系统已完全停止
echo ========================================
echo.
echo 5秒后本窗口将自动关闭...
timeout /t 5 /nobreak >nul
exit /b 0
