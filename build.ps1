# 打包成免安装 exe（onedir，含 ffmpeg）
# 用法：powershell -ExecutionPolicy Bypass -File build.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host "[1/3] 安装 PyInstaller ..."
py -m pip install --disable-pip-version-check -q pyinstaller

Write-Host "[2/3] 打包 ..."
py -m PyInstaller `
  --noconfirm --clean `
  --name SoundFerry `
  --onedir --console `
  --add-data "app/web;app/web" `
  --add-binary "bin/ffmpeg.exe;bin" `
  --collect-all yt_dlp `
  --collect-submodules uvicorn `
  --hidden-import uvicorn.logging `
  --hidden-import uvicorn.loops.auto `
  --hidden-import uvicorn.protocols.http.auto `
  app/main.py

Write-Host "[3/3] 复制运行所需目录 ..."
foreach ($d in @("output", "cache", "data")) {
  New-Item -ItemType Directory -Force -Path "dist/SoundFerry/$d" | Out-Null
}
Copy-Item -Path "启动.bat" -Destination "dist/SoundFerry/启动.bat" -Force
Write-Host "完成：dist/SoundFerry/SoundFerry.exe"
