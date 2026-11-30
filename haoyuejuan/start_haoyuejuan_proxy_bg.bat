@echo off
REM Start the Haoyuejuan essay grader proxy in the background (no window). Log: haoyuejuan_proxy.log
cd /d "%~dp0"
start "" pythonw haoyuejuan_proxy.py
