@echo off
REM 启动带远程调试端口的 Edge，供 CDP Proxy 连接
REM 用法：双击运行，或在终端执行 scripts\start-edge-debug.bat

set EDGE="C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not exist %EDGE% set EDGE="C:\Program Files\Google\Chrome\Application\chrome.exe"

set PROFILE_DIR=%TEMP%\offeragent-browser-profile
if not exist "%PROFILE_DIR%" mkdir "%PROFILE_DIR%"

echo 启动浏览器（调试端口 9222）...
start "" %EDGE% --remote-debugging-port=9222 --user-data-dir="%PROFILE_DIR%"

echo 浏览器已启动，可在另一个终端运行：python -m src.main web
