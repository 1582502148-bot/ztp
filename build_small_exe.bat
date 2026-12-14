@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "ROOT=%~dp0"
cd /d "%ROOT%"

echo ============================================================
echo  ZTP 集成工具 - 一键生成【最小体积】EXE
echo  方案: ZTP_Integrated_Tool_optimized.spec
echo        (排除 100+ 第三方/系统模块 + UPX 压缩 + 不打包固件)
echo ============================================================
echo.

REM ---------- 1) Python 环境 ----------
echo [1/5] 检查 Python 环境...
python --version
if errorlevel 1 (
  echo 错误: 未找到 python，请先安装 Python 3.7+ 并加入 PATH
  pause & exit /b 1
)

REM ---------- 2) PyInstaller ----------
echo [2/5] 检查 PyInstaller...
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
  echo    PyInstaller 未安装，正在安装(可能需要一两分钟)...
  python -m pip install --quiet --upgrade pyinstaller
  if errorlevel 1 (
    echo    安装失败，请手动执行: python -m pip install pyinstaller
    pause & exit /b 1
  )
) else (
  echo    PyInstaller 已就绪
)

REM ---------- 3) UPX 压缩工具 ----------
echo [3/5] 准备 UPX 压缩工具...
set "UPX_DIR=%ROOT%upx-5.0.2-win64"
set "UPX_EXE=%UPX_DIR%\upx.exe"
set "USE_UPX=1"
if exist "%UPX_EXE%" (
  echo    UPX 已存在: %UPX_EXE%
) else (
  echo    正在下载 UPX 5.0.2 (win64)...
  set "UPX_ZIP=%TEMP%\upx-5.0.2-win64.zip"
  powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://github.com/upx/upx/releases/download/v5.0.2/upx-5.0.2-win64.zip' -OutFile '%UPX_ZIP%'" >nul 2>&1
  if exist "%UPX_ZIP%" (
    powershell -NoProfile -Command "Expand-Archive -Path '%UPX_ZIP%' -DestinationPath '%ROOT%' -Force" >nul 2>&1
    if exist "%UPX_EXE%" (
      echo    UPX 下载并解压成功
    ) else (
      echo    [警告] UPX 解压失败，将不使用 UPX 压缩(体积会偏大)
      set "USE_UPX=0"
    )
    del /q "%UPX_ZIP%" 2>nul
  ) else (
    echo    [警告] UPX 下载失败(可能无外网)，将不使用 UPX 压缩
    set "USE_UPX=0"
  )
)

REM ---------- 4) 清理旧产物 ----------
echo [4/5] 清理旧构建产物(dist/build)...
if exist "dist" rmdir /s /q "dist" 2>nul
if exist "build" rmdir /s /q "build" 2>nul

REM ---------- 5) 构建 ----------
echo [5/5] 开始打包(应用优化 spec)...
if "%USE_UPX%"=="1" (
  python -m PyInstaller --upx-dir="%UPX_DIR%" "ZTP_Integrated_Tool_optimized.spec"
) else (
  python -m PyInstaller --noupx "ZTP_Integrated_Tool_optimized.spec"
)

if errorlevel 1 (
  echo.
  echo ============================================================
  echo  打包失败！请查看上面的错误信息。
  echo  常见原因: 若提示缺少某模块，编辑
  echo  ZTP_Integrated_Tool_optimized.spec 的 excluded_modules 列表，
  echo  把对应模块从排除项里去掉后重试。
  echo ============================================================
  pause & exit /b 1
)

echo.
echo ============================================================
echo  打包成功！
if exist "dist\ZTP_Integrated_Tool.exe" (
  for %%f in ("dist\ZTP_Integrated_Tool.exe") do (
    set /a sz=%%~zf/1024/1024
    echo  EXE 文件 : dist\ZTP_Integrated_Tool.exe
    echo  体积约   : !sz! MB (%%~zf 字节)
  )
)
echo.
echo  注意: 优化版 EXE 不含 version/configuration/scripts，
echo  分发时请把这三个文件夹与 EXE 放在同一目录。
echo ============================================================
echo 按任意键退出...
pause >nul
