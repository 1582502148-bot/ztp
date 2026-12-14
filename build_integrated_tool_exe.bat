@echo off
chcp 65001
echo ========================================
echo ZTP 集成管理工具 - 打包成EXE文件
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
echo 正在安装依赖包...
pip install pyinstaller>=4.0
if %errorlevel% neq 0 (
    echo 警告：依赖包安装可能有问题，但继续尝试打包...
)

echo.
echo 正在创建必要的目录结构...
if not exist "version" mkdir version
if not exist "配置文件" mkdir 配置文件
if not exist "configuration" mkdir configuration
if not exist "scripts" mkdir scripts

echo.
echo 正在打包成EXE文件...
echo 这可能需要几分钟时间，请耐心等待...

rem 打包命令，包含必要的数据目录和依赖文件
pyinstaller --onefile --windowed --name="ZTP集成管理工具" --icon=NONE ^^
    --add-data="version;version" ^^
    --add-data="配置文件;配置文件" ^^
    --add-data="configuration;configuration" ^^
    --add-data="scripts;scripts" ^^
    --add-data="comware.py;." ^^
    --add-data="ztp_config.json;." ^^
    --hidden-import=tkinter ^^
    --hidden-import=tkinter.ttk ^^
    --hidden-import=tkinter.messagebox ^^
    --hidden-import=tkinter.filedialog ^^
    --hidden-import=tkinter.scrolledtext ^^
    ztp_integrated_tool.py

if %errorlevel% eq 0 (
    echo.
    echo ========================================
    echo 打包成功！
    echo ========================================
    echo EXE文件位置：dist\ZTP集成管理工具.exe
    echo.
    echo 功能说明：
    echo - HTTP文件服务器：提供版本文件和配置文件下载
    echo - 设备管理：管理设备配置信息
    echo - 型号管理：管理设备型号模板
    echo - 脚本生成：自动生成ZTP升级脚本
    echo - 实时监控：监控设备连接和下载进度
    echo.
    echo 使用说明：
    echo 1. EXE文件已包含所有必要的目录结构和依赖文件
    echo 2. 包含comware.py模块和ZTP脚本模板
    echo 3. 首次运行会自动创建配置文件
    echo 4. 将版本文件放入version目录
    echo 5. 将配置文件放入configuration目录
    echo 6. 无需Python环境，可在任何Windows系统独立运行
    echo 7. 支持完整的版本匹配和升级逻辑
    echo.
    set /p open_dir="是否打开输出目录？(Y/N): "
    if /i "%open_dir%"=="Y" (
        explorer dist
    )
) else (
    echo.
    echo ========================================
    echo 打包失败！
    echo ========================================
    echo 请检查错误信息并重试
    echo 常见问题：
    echo 1. 确保Python版本为3.7+
    echo 2. 确保pyinstaller版本为4.0+
    echo 3. 检查防病毒软件是否阻止
    echo 4. 确保有足够的磁盘空间
    echo.
)

echo 打包完成！
echo 按任意键退出...
pause > nul