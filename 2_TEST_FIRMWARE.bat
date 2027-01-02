@echo off
chcp 65001 >nul
cd /d "%~dp0test"
where gcc >nul 2>nul || echo Нет gcc в PATH: установите MSYS2 или WinLibs, иначе проверка будет пропущена.
python -m unittest -v test_firmware
pause
