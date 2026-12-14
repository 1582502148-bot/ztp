@echo off
chcp 65001 >nul
echo ========================================
echo ZTP文件服务器 EXE打包工具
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

:: 检查源文件和目录
echo [4/5] 检查源文件和目录...
if not exist "ztp_file_server.py" (
    echo 错误：未找到ztp_file_server.py文件
    echo 请确保该文件在当前目录中
    pause
    exit /b 1
)

:: 检查必要的目录
if not exist "version" (
    echo 创建version目录...
    mkdir "version"
)

if not exist "配置文件" (
    echo 创建配置文件目录...
    mkdir "配置文件"
)

if not exist "scripts" (
    echo 创建scripts目录...
    mkdir "scripts"
)

echo 源文件和目录检查完成
echo.

:: 开始打包
echo [5/5] 开始打包为EXE文件...
echo 正在使用pyinstaller打包，请稍候...
echo.

pyinstaller --onefile ^^
    --windowed ^^
    --name="ZTP文件服务器" ^^
    --icon=NONE ^^
    --add-data="version;version" ^^
    --add-data="配置文件;配置文件" ^^
    --add-data="scripts;scripts" ^^
    --hidden-import=tkinter ^^
    --hidden-import=tkinter.ttk ^^
    --hidden-import=tkinter.messagebox ^^
    --hidden-import=tkinter.filedialog ^^
    --hidden-import=tkinter.scrolledtext ^^
    --hidden-import=http.server ^^
    --hidden-import=socketserver ^^
    --hidden-import=urllib.parse ^^
    --hidden-import=threading ^^
    --hidden-import=socket ^^
    --hidden-import=json ^^
    --hidden-import=csv ^^
    --distpath="dist" ^^
    --workpath="build" ^^
    --specpath="." ^^
    ztp_file_server.py

if errorlevel 1 (
    echo.
    echo ========================================
    echo 打包失败！
    echo ========================================
    echo 可能的原因：
    echo 1. Python环境配置问题
    echo 2. pyinstaller版本不兼容
    echo 3. 缺少必要的依赖包
    echo 4. 杀毒软件阻止
    echo.
    echo 建议解决方案：
    echo 1. 更新Python到最新版本
    echo 2. 重新安装pyinstaller: pip install --upgrade pyinstaller
    echo 3. 临时关闭杀毒软件
    echo 4. 以管理员身份运行此脚本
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
echo   可执行文件: dist\ZTP文件服务器.exe
echo   构建文件夹: build\
echo   规格文件: ZTP文件服务器.spec
echo.
echo 文件大小信息：
if exist "dist\ZTP文件服务器.exe" (
    for %%I in ("dist\ZTP文件服务器.exe") do echo   EXE文件大小: %%~zI 字节
)
echo.
echo 部署说明：
echo 1. 将生成的EXE文件复制到目标位置
echo 2. 确保以下目录与EXE文件在同一目录：
echo    - version\        (存放版本文件)
echo    - 配置文件\      (存放配置文件)
echo    - scripts\       (存放脚本文件)
echo 3. 双击运行EXE文件即可启动服务器
echo.
echo 使用说明：
echo • 启动后会显示本机IP地址
echo • 默认HTTP端口80，可在界面中修改
echo • 设备可通过 http://服务器IP/文件路径 下载文件
echo • 支持实时监控设备连接和下载进度
echo • 所有操作都有详细的日志记录
echo.
echo 注意事项：
echo • 如果使用80端口，可能需要管理员权限
echo • 确保防火墙允许相应端口的访问
echo • 建议在局域网环境中使用
echo.

:: 创建快速启动脚本
echo 创建快速启动脚本...
echo @echo off > "启动ZTP文件服务器.bat"
echo cd /d "%%~dp0" >> "启动ZTP文件服务器.bat"
echo if exist "dist\ZTP文件服务器.exe" ( >> "启动ZTP文件服务器.bat"
echo     "dist\ZTP文件服务器.exe" >> "启动ZTP文件服务器.bat"
echo ) else ( >> "启动ZTP文件服务器.bat"
echo     echo 错误：未找到ZTP文件服务器.exe >> "启动ZTP文件服务器.bat"
echo     pause >> "启动ZTP文件服务器.bat"
echo ) >> "启动ZTP文件服务器.bat"
echo 快速启动脚本已创建: 启动ZTP文件服务器.bat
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