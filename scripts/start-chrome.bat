@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

rem ============================================================
rem  用远程调试端口启动 Chrome（offeragent 需要）
rem  双击即可运行；Chrome 会使用独立配置目录，不影响你日常浏览
rem ============================================================

set "PORT=9222"
set "PROFILE=%TEMP%\chrome-offeragent"
set "CHROME="

if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" set "CHROME=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"

if "%CHROME%"=="" (
    echo [错误] 没有找到 Google Chrome，请先安装：https://www.google.com/chrome/
    pause
    exit /b 1
)

echo 正在启动 Chrome（远程调试端口 %PORT%，配置目录 %PROFILE%）...
start "" "%CHROME%" --remote-debugging-port=%PORT% --user-data-dir="%PROFILE%" about:blank

where curl >nul 2>nul
if errorlevel 1 (
    echo [提示] 系统没有 curl，无法自动检测。请在浏览器打开 http://127.0.0.1:%PORT%/json/version 确认。
    goto :end
)

echo 等待调试端口就绪（最多 10 秒）...
set "READY="
for /l %%i in (1,1,10) do (
    curl -s -o nul --max-time 1 "http://127.0.0.1:%PORT%/json/version"
    if !errorlevel! equ 0 (
        set "READY=1"
        goto :ready
    )
    timeout /t 1 >nul
)

:ready
if defined READY (
    echo [成功] Chrome 远程调试已就绪：http://127.0.0.1:%PORT%
    echo        下一步：运行 scripts\start-web.bat 启动 Web 界面。
    echo        提示：该窗口使用独立配置目录，招聘网站需要在这里重新登录一次。
) else (
    echo [失败] 端口 %PORT% 没有就绪，可尝试：
    echo        - 关闭所有 Chrome 窗口后重新双击本脚本
    echo        - 确认没有其他程序占用 %PORT% 端口
)

:end
echo.
pause
