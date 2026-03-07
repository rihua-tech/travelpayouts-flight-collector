@echo off
cd /d E:\MGA\flydena-flight-collector

"C:\Program Files\Python314\python.exe" -u collector.py >> task.log 2>&1
echo.>> task.log
echo ==== finished %date% %time% ====>> task.log
