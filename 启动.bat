@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 音渡 SoundFerry
set PYTHONUTF8=1

:: ============================================================
:: 可选：bin/ffmpeg.exe 不存在时，从 gyan.dev 下载 Windows build
:: 普通用户不需要这步（imageio-ffmpeg 会在运行时自动拉 ffmpeg），
:: 只有要打包 exe 的开发者才需要手动执行一次。
:: ============================================================
if not exist "bin\ffmpeg.exe" (
    if "%1"=="--download-ffmpeg" goto download_ffmpeg
    :: 非强制：检测到 bin 空时提示一下，不阻塞启动
    if not exist "bin" mkdir bin >nul 2>nul
)

where py >nul 2>nul
if errorlevel 1 goto use_python

py -c "import fastapi, uvicorn, yt_dlp, imageio_ffmpeg" >nul 2>nul
if errorlevel 1 (
    echo [首次运行] 正在安装依赖，请稍候...
    py -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 (
        echo.
        echo 依赖安装失败，请检查网络或手动执行: py -m pip install -r requirements.txt
        pause
        exit /b 1
    )
)
py -m app.main
goto end

:use_python
python -c "import fastapi, uvicorn, yt_dlp, imageio_ffmpeg" >nul 2>nul
if errorlevel 1 (
    echo [首次运行] 正在安装依赖，请稍候...
    python -m pip install --disable-pip-version-check -r requirements.txt
)
python -m app.main
goto end

:download_ffmpeg
echo.
echo [开发者模式] 下载 ffmpeg 到 bin\ffmpeg.exe ...
echo （首次下载约 70MB，之后打包 exe 时会被 PyInstaller 捆进去）
echo.
if not exist "bin" mkdir bin
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference='SilentlyContinue';" ^
  "$zip='bin\ffmpeg.zip';" ^
  "$url='https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip';" ^
  "Write-Host ('下载 ' + $url);" ^
  "Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing;" ^
  "Write-Host '解压 ...';" ^
  "Expand-Archive -Path $zip -DestinationPath bin\ -Force;" ^
  "$src = Get-ChildItem bin\ -Recurse -Filter ffmpeg.exe | Select-Object -First 1;" ^
  "if ($src) { Move-Item $src.FullName bin\ffmpeg.exe -Force };" ^
  "Remove-Item $zip -Force -ErrorAction SilentlyContinue;" ^
  "Get-ChildItem bin\ -Directory | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue;" ^
  "Write-Host '完成：bin\ffmpeg.exe'"
if errorlevel 1 (
    echo.
    echo 下载失败。可手动去 https://www.gyan.dev/ffmpeg/builds/ 下载
    echo ffmpeg-release-essentials.zip，解压后把 ffmpeg.exe 放到 bin\
    pause
    exit /b 1
)
goto end

:end
if errorlevel 1 pause
