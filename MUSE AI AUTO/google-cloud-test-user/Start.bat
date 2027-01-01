@echo off
setlocal
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 goto missing_node
where py >nul 2>nul
if errorlevel 1 goto missing_python
call npm install --ignore-scripts --no-audit --no-fund
if errorlevel 1 goto error
py -3 app.py
if errorlevel 1 goto error
exit /b 0
:missing_node
echo Node.js 20 or newer is required.
goto error
:missing_python
echo Python 3.10 or newer is required.
:error
echo The app could not start. See the message above.
pause
exit /b 1
