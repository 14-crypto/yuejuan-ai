@echo off
chcp 65001 >nul
title Haoyuejuan Essay AI Grader Proxy
cd /d "%~dp0"
python haoyuejuan_proxy.py
pause
