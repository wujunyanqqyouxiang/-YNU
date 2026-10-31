@echo off
REM ============================================================
REM  YunXiaoZhu UI launcher - double click to start
REM  All content is ASCII-only on purpose: paths are resolved at
REM  runtime via %~dp0 so nothing with non-ASCII chars is written
REM  into this file (Windows consoles mangle those otherwise).
REM ============================================================
setlocal
chcp 65001 >nul
pushd "%~dp0"

set "PY=C:\Users\wujunyan\AppData\Local\Programs\Python\Python311\python.exe"
if not exist "%PY%" set "PY=python"

REM ------------------------------------------------------------
REM  Stale-instance guard.
REM  A page is read from disk on every request, but Python modules
REM  are imported ONCE at process start. If an older instance still
REM  owns port 8100, this launcher's own ui_server.py cannot bind,
REM  and the browser would show the NEW page talking to the OLD
REM  backend - "looks fine, answers with stale logic". That is the
REM  hardest kind of mismatch to notice, so stop the old one first.
REM ------------------------------------------------------------
set "OLDPID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /r /c:"127.0.0.1:8100 .*LISTENING"') do set "OLDPID=%%P"
if defined OLDPID (
  echo [WARN] Port 8100 is held by PID %OLDPID%.
  echo        Stopping it so this window serves the code you just edited...
  taskkill /f /pid %OLDPID% >nul 2>&1
  timeout /t 2 >nul
)

REM Load the key from agentguard/.env if it exists (never echoed).
if exist "agentguard\.env" (
  for /f "usebackq tokens=1,* delims==" %%A in (`findstr /b DEEPSEEK_API_KEY^= "agentguard\.env"`) do (
    set "DEEPSEEK_API_KEY=%%B"
  )
)

echo Starting YunXiaoZhu at http://127.0.0.1:8100/
echo (Close this window or press Ctrl+C to stop)
start "" http://127.0.0.1:8100/

pushd yxy-agent
"%PY%" ui_server.py
popd
popd
pause
