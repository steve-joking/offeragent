@echo off
chcp 65001 >nul
setlocal

rem ============================================================
rem  一键启动 offeragent Web 界面（Windows）
rem  首次运行会自动创建 .venv 并安装依赖，之后直接启动
rem  前提：已用 scripts\start-chrome.bat 启动带调试端口的 Chrome
rem ============================================================

cd /d "%~dp0.."
echo 工作目录：%CD%

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到 python 命令。请安装 Python 3.10 及以上，并勾选 "Add Python to PATH"。
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 创建虚拟环境 .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请确认 Python 版本 >= 3.10。
        pause
        exit /b 1
    )
) else (
    echo [1/3] 已存在虚拟环境 .venv，跳过创建
)

echo [2/3] 安装依赖 ...
".venv\Scripts\python.exe" -m pip install -q --upgrade pip
".venv\Scripts\python.exe" -m pip install -q -e .
if errorlevel 1 (
    echo [提示] pip install -e . 失败（可能是 Python 版本低于 pyproject 要求），改为直接安装依赖 ...
    ".venv\Scripts\python.exe" -m pip install -q "httpx>=0.27.0" "openai>=1.30.0" "pyyaml>=6.0" "rich>=13.0" "pydantic>=2.0" "fastapi>=0.110" "uvicorn>=0.29"
)

if not exist ".env" (
    if exist ".env.example" (
        echo [提示] 未找到 .env，已从 .env.example 复制一份，请填入 DEEPSEEK_API_KEY
        copy /y ".env.example" ".env" >nul
    )
)

echo [3/3] 启动 Web 界面：http://127.0.0.1:8800
echo       按 Ctrl+C 停止服务
echo.
".venv\Scripts\python.exe" -m src.main web

pause
