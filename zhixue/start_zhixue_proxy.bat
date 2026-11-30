@echo off
chcp 65001 >nul
title Zhixue AI Grader Proxy
cd /d "%~dp0"
python zhixue_proxy.py
pause
