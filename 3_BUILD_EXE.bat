@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install pyinstaller pyserial
python -m PyInstaller --onefile --noconsole LFM_RUS.py
if errorlevel 1 (pause & exit /b 1)
copy /y dist\LFM_RUS.exe LFM_RUS.exe
echo Готово: LFM_RUS.exe
pause
