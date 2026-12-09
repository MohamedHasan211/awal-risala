@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
if not defined PY if exist "%ProgramFiles%\Python313\python.exe" set "PY=%ProgramFiles%\Python313\python.exe"
if not defined PY if exist "%ProgramFiles%\Python312\python.exe" set "PY=%ProgramFiles%\Python312\python.exe"
if not defined PY if exist "%ProgramFiles%\Python311\python.exe" set "PY=%ProgramFiles%\Python311\python.exe"
if not defined PY for /f "delims=" %%I in ('where python 2^>nul') do if not defined PY set "PY=%%I"
if not defined PY echo   Python is not installed. Install it from python.org, tick "Add python.exe to PATH", then run this file again.
if not defined PY pause
if not defined PY exit /b 1
if not exist "awal_risala.py" echo   awal_risala.py is missing next to run.bat.
if not exist "awal_risala.py" pause
if not exist "awal_risala.py" exit /b 1
echo   Awal Risala. The form opens in your browser.
echo   Keep this window open while you work. Closing it stops the tool.
echo.
"%PY%" awal_risala.py
echo.
echo   Closed. Press any key to close this window.
pause >nul
