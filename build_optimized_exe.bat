@echo off
chcp 65001
echo ========================================
echo ZTP 集成管理工具 - 超级优化打包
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
echo 正在清理旧的打包文件...
if exist "dist" rmdir /s /q dist
if exist "build" rmdir /s /q build

echo.
echo 正在使用优化配置打包...
echo 这将显著减小EXE文件大小，请耐心等待...

rem 使用优化的spec文件进行打包
pyinstaller ZTP_Integrated_Tool_optimized.spec

if %errorlevel% eq 0 (
    echo.
    echo ========================================
    echo 超级优化打包成功！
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
    echo 优化效果：
    echo - 排除了100+个不必要的第三方库
    echo - 启用UPX压缩和符号剥离
    echo - 过滤不必要的二进制文件和Python模块
    echo - 仅包含核心tkinter GUI功能
    echo - 预计文件大小减少50-70%%
    echo.
    echo 注意事项：
    echo - 如果程序运行时提示缺少模块，请检查excludes列表
    echo - 首次运行建议在有网络的环境下测试
    echo - 确保目标机器有必要的系统库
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
    echo 可能的解决方案：
    echo 1. 检查ZTP_Integrated_Tool_optimized.spec文件是否存在
    echo 2. 确保ztp_integrated_tool.py文件存在
    echo 3. 检查excludes列表是否过于激进
    echo 4. 尝试注释掉部分exclude模块
    echo.
)

echo 打包完成！
echo 按任意键退出...
pause > nul