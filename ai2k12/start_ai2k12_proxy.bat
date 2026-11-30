@echo off
chcp 65001 >nul
title Ai2k12 AI Grader Proxy
cd /d "%~dp0"
python ai2k12_proxy.py
pause
