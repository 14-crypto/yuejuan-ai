@echo off
chcp 65001 >nul
title Build AI YueJuan exe
cd /d "%~dp0"
python build.py
pause
