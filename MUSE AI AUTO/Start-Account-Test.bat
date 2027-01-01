@echo off
setlocal
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 goto missing_node
where py >nul 2>nul
if errorlevel 1 goto missing_python
pushd "HM-Muse-Account-Creator"
call npm install --ignore-scripts --no-audit --no-fund
if errorlevel 1 goto install_error
call npx --no-install playwright install chromium
if errorlevel 1 goto install_error
popd
call "fake-mail-test\Start.bat"
exit /b %errorlevel%
:install_error
popd
echo Browser dependency installation failed.
pause
exit /b 1
:missing_node
echo Node.js 20 or newer is required.
pause
exit /b 1
:missing_python
echo Python 3.10 or newer is required.
pause
exit /b 1
