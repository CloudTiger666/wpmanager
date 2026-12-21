@echo off
python -m PyInstaller --noconfirm launcher.spec
if errorlevel 1 exit /b 1
echo Output: dist\wpmanager.exe
