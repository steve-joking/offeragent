@echo off
REM 启动 offeragent Web 界面（Windows）
REM 优先使用项目虚拟环境 .venv，否则使用系统 Python

cd /d "%~dp0.."

if exist ".venv\Scripts\python.exe" (
    set PYTHON=.venv\Scripts\python.exe
) else (
    set PYTHON=python
)

echo 使用 Python: %PYTHON%
%PYTHON% -m src.main web
