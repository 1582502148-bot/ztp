@echo off
setlocal
cd /d "%~dp0"

rem pythonw 优先（无黑窗）；找不到则回退 python（带控制台）
set "PYW=pythonw"
where pythonw >nul 2>&1
if errorlevel 1 set "PYW=python"

echo [%date% %time%] Starting ZTP GUI > "_gui_error.log"
"%PYW%" --version >> "_gui_error.log" 2>&1
echo [%date% %time%] Launching script... >> "_gui_error.log"

"%PYW%" "%~dp0ztp_integrated_tool.py" >> "_gui_error.log" 2>&1

echo [%date% %time%] Script exited with code %ERRORLEVEL% >> "_gui_error.log"
exit /b %ERRORLEVEL%
