@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "D=%~dp0"
set "D=%D:~0,-1%"
echo.
echo   This deletes Awal Risala and everything it saved:
echo     the form, the messages, the history, the reports.
echo   Folder: %D%
echo.
set /p ANS=  Type YES to delete everything: 
if /i not "%ANS%"=="YES" (
  echo   Nothing was deleted.
  timeout /t 3 >nul
  exit /b 0
)
> "%TEMP%\awal_risala_cleanup.bat" echo @echo off
>>"%TEMP%\awal_risala_cleanup.bat" echo timeout /t 2 ^>nul
>>"%TEMP%\awal_risala_cleanup.bat" echo rmdir /s /q "%D%"
>>"%TEMP%\awal_risala_cleanup.bat" echo del "%%~f0" ^>nul
start "" /min "%TEMP%\awal_risala_cleanup.bat"
echo   Deleted. This window closes on its own.
timeout /t 3 >nul
exit /b 0
