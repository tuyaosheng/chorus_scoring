@echo off
:: 杀掉占用 5000 端口的残留进程
for /f "tokens=5" %%a in ('netstat -aon 2^>nul ^| findstr ":5000 " ^| findstr "LISTENING"') do (
    taskkill /f /pid %%a >nul 2>&1
)
"%~dp0python\python.exe" "%~dp0app.py"
pause
