@echo off
setlocal
title Wi-Fi Doctor
cd /d "%~dp0"
if not exist "tools\find_python.bat" goto :notextracted

call tools\find_python.bat
if not defined PYTHON (
    echo Python was not found. Run setup.bat first.
    goto :end
)
%PYTHON% app.py --open
goto :end

:notextracted
echo Please extract the whole zip first: right-click it and choose "Extract All".

:end
echo.
pause
