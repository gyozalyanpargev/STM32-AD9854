@echo off
cd /d "%~dp0"
python LFM_RUS.py
if errorlevel 1 pause
