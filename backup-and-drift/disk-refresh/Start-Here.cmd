@echo off
setlocal
cd /d "%~dp0"

set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python 3 was not found.
  echo.
  echo Install it from https://www.python.org/downloads/
  echo Tick "Add python.exe to PATH", then run this file again.
  echo Or, in a terminal:  winget install -e --id Python.Python.3.12
  echo.
  pause
  exit /b 1
)

%PY% "%~dp0diskrefresh.py" %*
set "ERR=%ERRORLEVEL%"
echo.
pause
exit /b %ERR%
