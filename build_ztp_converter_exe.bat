@echo off
chcp 65001 >nul
echo ========================================
echo ZTP脚本转换器 EXE打包工具
echo ========================================
echo.

:: 检查Python环境
echo [1/5] 检查Python环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo 错误：未找到Python环境，请先安装Python 3.6+
    pause
    exit /b 1
)
echo Python环境检查通过
echo.

:: 检查pip
echo [2/5] 检查pip...
pip --version >nul 2>&1
if errorlevel 1 (
    echo 错误：未找到pip，请检查Python安装
    pause
    exit /b 1
)
echo pip检查通过
echo.

:: 安装依赖包
echo [3/5] 安装依赖包...
echo 正在安装pyinstaller...
pip install pyinstaller>=4.0 --quiet
if errorlevel 1 (
    echo 警告：pyinstaller安装可能有问题，继续尝试打包...
)
echo 依赖包安装完成
echo.

:: 检查源文件
echo [4/5] 检查源文件...
if not exist "ztp_script_converter.py" (
    echo 错误：未找到ztp_script_converter.py文件
    echo 请确保该文件在当前目录中
    pause
    exit /b 1
)
echo 源文件检查通过
echo.

:: 开始打包
echo [5/5] 开始打包为EXE文件...
echo 正在使用pyinstaller打包，请稍候...
echo.

pyinstaller --onefile ^^
    --windowed ^^
    --name="ZTP脚本转换器" ^^
    --icon=NONE ^^
    --add-data="scripts;scripts" ^^
    --hidden-import=tkinter ^^
    --hidden-import=tkinter.ttk ^^
    --hidden-import=tkinter.messagebox ^^
    --hidden-import=tkinter.filedialog ^^
    --hidden-import=tkinter.scrolledtext ^^
    --distpath="dist" ^^
    --workpath="build" ^^
    --specpath="." ^^
    ztp_script_converter.py

if errorlevel 1 (
    echo.
    echo ========================================
    echo 打包失败！
    echo ========================================
    echo 可能的原因：
    echo 1. Python环境配置问题
    echo 2. pyinstaller版本不兼容
    echo 3. 缺少必要的依赖包
    echo.
    echo 建议解决方案：
    echo 1. 更新Python到最新版本
    echo 2. 重新安装pyinstaller: pip install --upgrade pyinstaller
    echo 3. 检查是否有杀毒软件阻止
    echo.
    pause
    exit /b 1
)

echo.
echo ========================================
echo 打包成功！
echo ========================================
echo.
echo 生成的文件位置：
echo   可执行文件: dist\ZTP脚本转换器.exe
echo   构建文件夹: build\
echo   规格文件: ZTP脚本转换器.spec
echo.
echo 文件大小信息：
if exist "dist\ZTP脚本转换器.exe" (
    for %%I in ("dist\ZTP脚本转换器.exe") do echo   EXE文件大小: %%~zI 字节
)
echo.
echo 使用说明：
echo 1. 将生成的EXE文件复制到目标位置
echo 2. EXE文件已包含所有必要的脚本内容，无需额外文件
echo 3. 双击运行EXE文件即可使用
echo.
echo 注意事项：
echo • 生成的脚本仍需要在H3C设备上运行
echo • 转换器只是帮助管理和生成脚本
echo • 建议在测试环境中验证生成的脚本
echo.

:: 询问是否打开输出目录
set /p open_dir="是否打开输出目录？(y/n): "
if /i "%open_dir%"=="y" (
    if exist "dist" (
        explorer "dist"
    )
)

echo.
echo 打包完成！按任意键退出...
pause >nul