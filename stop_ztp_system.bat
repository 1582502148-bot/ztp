@echo off
chcp 65001 >nul
echo ========================================
echo           ZTP系统停止脚本
echo ========================================
echo.

echo [1/2] 停止HTTP文件服务器...
taskkill /f /im python.exe /fi "WINDOWTITLE eq ZTP-HTTP服务器" >nul 2>&1
taskkill /f /im pythonw.exe >nul 2>&1
if errorlevel 1 (
    echo 未找到运行中的HTTP服务器进程
) else (
    echo HTTP服务器已停止
)

echo.
echo [2/2] 停止ZTP管理工具...
taskkill /f /im python.exe /fi "WINDOWTITLE eq ZTP-管理工具" >nul 2>&1
taskkill /f /im pythonw.exe >nul 2>&1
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