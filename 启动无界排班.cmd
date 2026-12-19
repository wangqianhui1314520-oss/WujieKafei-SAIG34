@echo off
setlocal
chcp 65001 >nul
title 无界咖啡馆 · 远程上岗排班
cd /d "%~dp0"
where python.exe >nul 2>nul
if errorlevel 1 (
  echo 没有找到 Python。请先安装 Python 3.10 或更新版本，并勾选 Add python.exe to PATH。
  pause
  exit /b 1
)
python -B -X utf8 server.py --open
if errorlevel 1 pause
