@echo off
setlocal
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
if exist "%~dp0..\.local\python\Scripts\python.exe" (
    "%~dp0..\.local\python\Scripts\python.exe" -B "%~dp0foundation.py" %*
) else (
    py -3 -B "%~dp0foundation.py" %*
)
exit /b %errorlevel%
