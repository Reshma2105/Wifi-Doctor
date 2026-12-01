@echo off
rem Sets PYTHON to a Python 3.10+ command, or leaves it empty.
set "PYTHON="
for %%P in ("py -3" "python") do call :try %%~P
if defined PYTHON exit /b 0
for %%V in (313 312 311 310) do call :try "%LocalAppData%\Programs\Python\Python%%V\python.exe"
exit /b 0

:try
if defined PYTHON exit /b 0
%* -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set "PYTHON=%*"
exit /b 0
