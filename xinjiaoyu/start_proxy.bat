@echo off
chcp 65001 >nul
title AI Grader Proxy
cd /d "%~dp0"
python ai_grader_proxy.py
pause
