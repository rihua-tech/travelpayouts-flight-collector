@echo off
setlocal
cd /d "%~dp0.."

if not exist logs mkdir logs

"C:\Program Files\Python314\python.exe" -u collector.py >> logs\task.log 2>&1
echo.>> logs\task.log
echo ==== finished %date% %time% ====>> logs\task.log
