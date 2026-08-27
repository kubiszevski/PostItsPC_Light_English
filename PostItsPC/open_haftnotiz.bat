@echo off
setlocal
cd /d "%~dp0"

where pyw >nul 2>nul
if %errorlevel%==0 (
    start "" pyw -3 "postits_pc.py"
    exit /b 0
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "postits_pc.py"
    exit /b 0
)

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 "postits_pc.py"
    exit /b %errorlevel%
)

where python >nul 2>nul
if %errorlevel%==0 (
    python "postits_pc.py"
    exit /b %errorlevel%
)

echo.
echo Python 3 was not found on this computer.
echo Install Python from https://www.python.org/downloads/windows/
echo During installation, enable "Add Python to PATH".
echo.
pause
