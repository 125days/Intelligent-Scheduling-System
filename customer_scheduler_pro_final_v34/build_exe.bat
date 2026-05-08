@echo off
pyinstaller --onefile --windowed --name CustomerSchedulerPro --add-data "scheduler;scheduler" --add-data "ui;ui" app.py
pause
