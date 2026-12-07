@echo off
chcp 65001 >nul
setlocal

set "PY_CMD="
where python >nul 2>&1
if not errorlevel 1 set "PY_CMD=python"
if not defined PY_CMD (
    where py >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD goto :no_python

%PY_CMD% -B -c "import PIL, numpy, requests, imageio_ffmpeg, playwright, onnxruntime" >nul 2>&1
if not errorlevel 1 goto :run_studio

echo ================================================
echo   首次运行：检测到缺少部分 Python 依赖包
echo ================================================
echo.
set "ANS=Y"
set /p "ANS=是否立即自动安装 requirements.txt 依赖？[Y/n] (回车默认安装): "
if /i not "%ANS%"=="Y" goto :cancel_install

echo.
echo 正在安装依赖包，请稍候...
%PY_CMD% -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 goto :install_failed

echo.
echo 依赖安装完成，正在启动工作台...
echo.

:run_studio
%PY_CMD% -B "%~dp0scripts\studio.py" %*
if errorlevel 1 pause
exit /b %errorlevel%

:no_python
echo ================================================
echo   未检测到 Python 3 环境
echo ================================================
echo.
echo   方式 1: 安装 Python 3.10+ 并勾选 Add Python to PATH
echo           https://www.python.org/downloads/
echo.
echo   方式 2: 直接到 GitHub Releases 下载免安装单文件版
echo           SteamShowcaseStudio-win64.exe
echo.
pause
exit /b 1

:cancel_install
echo 已取消安装。可随时手动执行: pip install -r requirements.txt
pause
exit /b 1

:install_failed
echo.
echo 安装失败。若访问 PyPI 较慢，可改用国内镜像重试:
echo   %PY_CMD% -m pip install -r "%~dp0requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple
pause
exit /b 1