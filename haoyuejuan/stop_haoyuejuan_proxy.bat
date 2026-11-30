@echo off
REM Stop the background proxy listening on 127.0.0.1:8767
for /f "tokens=5" %%p in ('netstat -ano ^| findstr "127.0.0.1:8767" ^| findstr LISTENING') do taskkill /PID %%p /F
pause
