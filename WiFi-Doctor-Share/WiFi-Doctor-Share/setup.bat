@echo off
setlocal
title Wi-Fi Doctor setup
cd /d "%~dp0"
if not exist "tools\find_python.bat" goto :notextracted

echo [1/3] Looking for Python 3.10 or newer...
call tools\find_python.bat
if defined PYTHON goto :check

echo Python was not found. Wi-Fi Doctor needs it and nothing else.
where winget >nul 2>&1
if errorlevel 1 goto :manual
echo.
echo [2/3] Installing Python 3.12 with Windows' package manager (winget)...
echo If it asks you to accept terms, read them and answer.
winget install --exact --id Python.Python.3.12 --scope user
call tools\find_python.bat
if not defined PYTHON goto :manual

:check
echo Using: %PYTHON%
echo.
echo [3/3] Checking that the app works on this computer...
%PYTHON% -m unittest discover tests
if errorlevel 1 goto :failed
echo.
echo Setup finished. Now double-click run.bat
goto :end

:manual
echo.
echo Please install Python from https://www.python.org/downloads/
echo Tick "Add python.exe to PATH" during installation, then run setup.bat again.
goto :end

:failed
echo.
echo The self-check failed. Send a screenshot of this window to whoever shared the app.
goto :end

:notextracted
echo Please extract the whole zip first: right-click it and choose "Extract All".

:end
echo.
pause
