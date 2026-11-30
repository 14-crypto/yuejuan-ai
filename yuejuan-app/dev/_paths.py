# -*- coding: utf-8 -*-
r"""测试脚本共用的路径：都从本文件所在的位置推出来，不写死盘符和文件夹名，仓库放在哪里都能用。

仓库\                                  DEV_ROOT  源码都在这里，下面这些文件夹并列放着
    yuejuan-app\                       APP_SRC   软件界面、打包脚本（app.py、build.py）
        dev\                           DEV       本文件和所有测试脚本
    yuejuan-ext\ xinjiaoyu\ zhixue\ haoyuejuan\ ai2k12\    浏览器扩展、四个平台的转发程序和面板脚本（用 site_dir 取）
打包出来的 exe 在哪：build.OUT（默认是 仓库\dist，local.json 里可以改）
测试用的阅卷记录全是现造的假数据（fake_data.py），不用真实学生的东西。
"""
import os
import sys

DEV = os.path.dirname(os.path.abspath(__file__))
APP_SRC = os.path.dirname(DEV)
DEV_ROOT = os.path.dirname(APP_SRC)
sys.path.insert(0, APP_SRC)
import build  # noqa: E402
PRODUCT = build.OUT
EXE = os.path.join(PRODUCT, 'AI阅卷助手.exe')


def site_dir(name):
    """仓库下面的某个文件夹：xinjiaoyu / zhixue / haoyuejuan / ai2k12 / yuejuan-ext"""
    return os.path.join(DEV_ROOT, name)
