@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 音渡 SoundFerry
set PYTHONUTF8=1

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

:end
if errorlevel 1 pause
