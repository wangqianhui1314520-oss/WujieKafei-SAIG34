@echo off
setlocal
chcp 65001 >nul
title 配置云端 AI
cd /d "%~dp0"
where python.exe >nul 2>nul
if errorlevel 1 (
  echo 没有找到 Python。请先安装 Python 3.10 或更新版本。
  pause
  exit /b 1
)
echo 填写 OpenAI 兼容网关的地址和密钥。密钥输入时不显示，只写入本目录的 .env。
python -B -X utf8 ai.py --configure
echo.
echo 正在检查连通性...
python -B -X utf8 ai.py --check
pause
