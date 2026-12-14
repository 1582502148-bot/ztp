@echo off
echo ========================================
echo ZTP Integrated Tool - Build EXE
echo ========================================
echo.

echo Checking Python environment...
python --version
if %errorlevel% neq 0 (
    echo Error: Python not found, please install Python 3.7+
    pause
    exit /b 1
)

echo.
echo Checking source files...
if not exist "ztp_integrated_tool.py" (
    echo Error: Source file ztp_integrated_tool.py not found
    pause
    exit /b 1
)

echo.
echo Installing dependencies...
pip install pyinstaller>=4.0
if %errorlevel% neq 0 (
    echo Warning: Dependencies installation may have issues, but continuing...
)

echo.
echo Creating necessary directories...
if not exist "version" mkdir version
if not exist "configuration" mkdir configuration
if not exist "scripts" mkdir scripts

echo.
echo Building EXE file...
echo This may take several minutes, please wait...

pyinstaller --onefile --windowed --name="ZTP_Integrated_Tool" --icon=NONE --add-data="version;version" --add-data="configuration;configuration" --add-data="scripts;scripts" --add-data="comware.py;." --add-data="ztp_config.json;." --hidden-import=tkinter --hidden-import=tkinter.ttk --hidden-import=tkinter.messagebox --hidden-import=tkinter.filedialog --hidden-import=tkinter.scrolledtext ztp_integrated_tool.py

if %errorlevel% eq 0 (
    echo.
    echo ========================================
    echo Build successful!
    echo ========================================
    echo EXE file location: dist\ZTP_Integrated_Tool.exe
    echo.
    echo Features:
    echo - HTTP file server for version and config files
    echo - Device management
    echo - Model management  
    echo - Script generation
    echo - Real-time monitoring
    echo.
    echo Usage:
    echo 1. EXE includes all necessary directories and dependencies
    echo 2. Includes comware.py module and ZTP script templates
    echo 3. Config files will be created on first run
    echo 4. Put version files in version directory
    echo 5. Put config files in configuration directory
    echo 6. No Python environment required, runs independently
    echo 7. Supports complete version matching and upgrade logic
    echo.
    set /p open_dir="Open output directory? (Y/N): "
    if /i "%open_dir%"=="Y" (
        explorer dist
    )
) else (
    echo.
    echo ========================================
    echo Build failed!
    echo ========================================
    echo Please check error messages and retry
    echo Common issues:
    echo 1. Ensure Python version is 3.7+
    echo 2. Ensure pyinstaller version is 4.0+
    echo 3. Check if antivirus software is blocking
    echo 4. Ensure sufficient disk space
    echo.
)

echo Build completed!
echo Press any key to exit...
pause > nul