@echo off
REM Xiaoming21 · 与开发版同一套应用（SPA + API），独立数据目录
cd /d %~dp0
set PYTHONIOENCODING=utf-8
if "%PORT%"=="" set PORT=18902
"J:\GAgent\venv\Scripts\python.exe" app\run_app.py >> server.log 2>> server.err
