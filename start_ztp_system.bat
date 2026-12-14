@echo off
chcp 65001 >nul
title H3C ZTP 系统启动器

cd /d "%~dp0"

echo ========================================
echo           ZTP系统一键启动脚本
echo ========================================
echo.

echo [1/3] 检查Python环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo 错误: 未找到Python环境，请先安装Python 3.x
    pause
    exit /b 1
)
echo Python环境检查通过

echo.
echo [2/3] 启动HTTP文件服务器(后台无黑框)...
start /b "" pythonw http_server.py >> http_server.log 2>&1
echo HTTP服务器已启动 (端口: 80)
echo 服务地址: http://172.16.0.1

echo.
echo [3/3] 等待2秒后启动ZTP管理工具(后台无黑框)...
timeout /t 2 /nobreak >nul
start /b "" pythonw ztp_integrated_tool.py >> ztp_gui.log 2>&1
echo ZTP管理工具已启动

echo.
echo ========================================
echo           系统启动完成！
echo ========================================
echo.
echo   使用说明:
echo   1. HTTP服务器运行在后台，提供文件下载服务
echo   2. ZTP管理工具用于配置设备参数和生成脚本
echo   3. 生成的脚本会自动保存到 scripts/ztp_script.py
echo   4. 交换机DHCP配置: bootfile-name "http://172.16.0.1/scripts/ztp_script.py"
echo.
echo   关闭系统请运行: stop_ztp_system_safe.bat
echo.
echo   5秒后本窗口将自动关闭...
timeout /t 5 /nobreak >nul
exit /b 0
