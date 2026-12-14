@echo off
chcp 65001
echo ========================================
echo ZTP 集成管理工具 - 优化打包成EXE文件
echo ========================================
echo.

echo 正在检查Python环境...
python --version
if %errorlevel% neq 0 (
    echo 错误：未找到Python环境，请先安装Python 3.7+
    pause
    exit /b 1
)

echo.
echo 正在检查源文件...
if not exist "ztp_integrated_tool.py" (
    echo 错误：未找到源文件 ztp_integrated_tool.py
    pause
    exit /b 1
)

echo.
echo 正在检查PyInstaller...
pyinstaller --version
if %errorlevel% neq 0 (
    echo 错误：未找到PyInstaller，正在安装...
    pip install pyinstaller
    if %errorlevel% neq 0 (
        echo 安装PyInstaller失败，请手动安装
        pause
        exit /b 1
    )
)

echo.
echo 正在创建必要的目录结构...
if not exist "version" mkdir version
if not exist "配置文件" mkdir 配置文件
if not exist "configuration" mkdir configuration
if not exist "scripts" mkdir scripts

echo.
echo 正在清理旧的打包文件...
if exist "dist" rmdir /s /q dist
if exist "build" rmdir /s /q build
if exist "*.spec" del /q *.spec

echo.
echo 正在优化打包成EXE文件...
echo 使用优化参数减小文件大小，这可能需要几分钟时间，请耐心等待...

rem 优化的打包命令，排除不必要的模块，使用UPX压缩
pyinstaller --onefile --windowed --name="ZTP_Integrated_Tool" ^
    --add-data="comware.py;." ^
    --add-data="ztp_config.json;." ^
    --hidden-import=tkinter ^
    --hidden-import=tkinter.ttk ^
    --hidden-import=tkinter.messagebox ^
    --hidden-import=tkinter.filedialog ^
    --hidden-import=tkinter.scrolledtext ^
    --exclude-module=matplotlib ^
    --exclude-module=numpy ^
    --exclude-module=scipy ^
    --exclude-module=pandas ^
    --exclude-module=PIL ^
    --exclude-module=cv2 ^
    --exclude-module=tensorflow ^
    --exclude-module=torch ^
    --exclude-module=sklearn ^
    --exclude-module=jupyter ^
    --exclude-module=notebook ^
    --exclude-module=IPython ^
    --exclude-module=pytest ^
    --exclude-module=setuptools ^
    --exclude-module=wheel ^
    --exclude-module=pip ^
    --exclude-module=distutils ^
    --exclude-module=email ^
    --exclude-module=xml ^
    --exclude-module=html ^
    --exclude-module=urllib3 ^
    --exclude-module=requests ^
    --exclude-module=certifi ^
    --exclude-module=charset_normalizer ^
    --exclude-module=idna ^
    --exclude-module=pytz ^
    --exclude-module=dateutil ^
    --exclude-module=six ^
    --exclude-module=packaging ^
    --exclude-module=pyparsing ^
    --upx-dir="C:\Program Files\upx" ^
    --strip ^
    --optimize=2 ^
    ztp_integrated_tool.py

if %errorlevel% eq 0 (
    echo.
    echo ========================================
    echo 优化打包成功！
    echo ========================================
    
    rem 显示文件大小信息
    echo 文件信息：
    for %%f in ("dist\ZTP_Integrated_Tool.exe") do (
        echo EXE文件大小：%%~zf 字节
        set /a size_mb=%%~zf/1024/1024
        echo 约 !size_mb! MB
    )
    echo EXE文件位置：dist\ZTP_Integrated_Tool.exe
    echo.
    echo 优化说明：
    echo - 排除了不必要的第三方库（如numpy、pandas等）
    echo - 使用UPX压缩减小文件大小
    echo - 启用代码优化和符号剥离
    echo - 仅包含核心功能所需的模块
    echo.
    echo 功能说明：
    echo - HTTP文件服务器：提供版本文件和配置文件下载
    echo - 设备管理：管理设备配置信息
    echo - 型号管理：管理设备型号模板
    echo - 脚本生成：自动生成ZTP升级脚本
    echo - 实时监控：监控设备连接和下载进度
    echo.
    echo 使用说明：
    echo 1. 将EXE文件复制到目标目录
    echo 2. 在同级目录创建version、configuration、scripts目录
    echo 3. 将版本文件放入version目录
    echo 4. 将配置文件放入configuration目录
    echo 5. 无需Python环境，可在任何Windows系统独立运行
    echo.
    set /p open_dir="是否打开输出目录？(Y/N): "
    if /i "%open_dir%"=="Y" (
        explorer dist
    )
) else (
    echo.
    echo ========================================
    echo 优化打包失败！
    echo ========================================
    echo 请检查错误信息并重试
    echo 常见问题：
    echo 1. 确保Python版本为3.7+
    echo 2. 确保pyinstaller版本为4.0+
    echo 3. 检查防病毒软件是否阻止
    echo 4. 确保有足够的磁盘空间
    echo 5. 如果UPX压缩失败，可以去掉--upx-dir参数
    echo.
)

echo 打包完成！
echo 按任意键退出...
pause > nul