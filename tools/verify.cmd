@echo off
setlocal
if exist "%~dp0..\.local\python\Scripts\python.exe" (
    "%~dp0..\.local\python\Scripts\python.exe" -I -B "%~dp0verify\main.py" %*
) else (
    py -3 -I -B "%~dp0verify\main.py" %*
)
exit /b %errorlevel%
