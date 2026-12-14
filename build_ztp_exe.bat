@echo off
chcp 65001
echo ========================================
echo H3C ZTP管理工具 - 打包成EXE文件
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
echo 正在安装依赖包...
pip install -r ztp_requirements.txt
if %errorlevel% neq 0 (
    echo 警告：依赖包安装可能有问题，但继续尝试打包...
)

echo.
echo 正在打包成EXE文件...
echo 这可能需要几分钟时间，请耐心等待...

pyinstaller --onefile --windowed --name="H3C_ZTP管理工具" --icon=NONE ztp_manager_tool.py

if %errorlevel% eq 0 (
    echo.
    echo ========================================
    echo 打包成功！
    echo ========================================
    echo EXE文件位置：dist\H3C_ZTP管理工具.exe
    echo.
    echo 功能说明：
    echo - 设备配置管理：添加、编辑、删除设备型号配置
    echo - 文件管理：管理升级文件（IPE、补丁文件）
    echo - ZTP脚本生成：根据配置自动生成ZTP脚本
    echo - 操作日志：记录所有操作过程
    echo.
    echo 您可以将此EXE文件复制到任何Windows电脑上运行
    echo 无需安装Python环境
    echo.
) else (
    echo.
    echo ========================================
    echo 打包失败！
    echo ========================================
    echo 请检查错误信息并重试
    echo.
)

echo 按任意键退出...
pause > nul