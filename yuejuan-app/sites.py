# -*- coding: utf-8 -*-
r"""
支持哪些阅卷网站。加一个网站：在这里登记一条，再在 ..\panel\ 里写一个同名的 js（怎么从网页上取答题图、填分、提交）。

  port      本机服务的端口（浏览器扩展里也写着，改了要一起改）
  origins   只接受这些网站的页面发来的请求（连同它们的子站）
  images    只替页面下载这些域名上的答题图；referer 是下载时带的来源
  jsonl     阅卷记录的文件名，pictures 是存答题图的文件夹（都在 阅卷记录\<网站名>\ 里）
  step      网站的打分框最小能填几分
"""

SITES = [
    {'key': 'xinjiaoyu', 'name': '新教育', 'port': 8765, 'unit': '份', 'domain': 'xinjiaoyu.cn', 'url': 'https://www.xinjiaoyu.cn/', 'avatar': ('新', '#E6F4EA', '#1E8E3E'),
     'origins': ('xinjiaoyu.cn', 'xinjiaoyu.com'), 'images': (), 'referer': 'https://www.xinjiaoyu.cn/', 'jsonl': 'ai_grader_log.jsonl', 'pictures': 'ai_grader_images', 'step': 1},
    {'key': 'zhixue', 'name': '智学网', 'port': 8766, 'unit': '份', 'domain': 'zhixue.com', 'url': 'https://www.zhixue.com/', 'avatar': ('智', '#E8F0FE', '#1A5FD8'),
     'origins': ('zhixue.com',), 'images': ('.aliyuncs.com', '.zhixue.com'), 'referer': 'https://www.zhixue.com/', 'jsonl': 'zhixue_log.jsonl', 'pictures': 'zhixue_images', 'step': 0.5},
    {'key': 'haoyuejuan', 'name': '阅小二', 'port': 8767, 'unit': '份', 'domain': 'haoyuejuan.com', 'url': 'https://www.haoyuejuan.com/', 'avatar': ('阅', '#FDF1E3', '#C25E0A'),
     'origins': ('haoyuejuan.com',), 'images': ('.wylkyj.com', '.aliyuncs.com', '.haoyuejuan.com'), 'referer': 'https://www.haoyuejuan.com/', 'jsonl': 'haoyuejuan_log.jsonl',
     'pictures': 'haoyuejuan_images', 'step': 1},
    {'key': 'ai2k12', 'name': '只有实验', 'port': 8769, 'unit': '份', 'domain': 'ai2k12.com', 'url': 'https://q.ai2k12.com/', 'avatar': ('实', '#F1E9FB', '#7A3FC0'),
     'origins': ('ai2k12.com',), 'images': ('.ai2k12.com',), 'referer': 'https://q.ai2k12.com/', 'jsonl': 'ai2k12_log.jsonl', 'pictures': 'ai2k12_images', 'step': 1,
     'extension': True},      # 阅卷区是跨域 iframe，页面连不了本机程序，请求由浏览器扩展代为转发
]
BY_KEY = {s['key']: s for s in SITES}


def resolve(v):
    """网站名（智学网）或 key（zhixue）-> key；认不出就是 None"""
    return next((s['key'] for s in SITES if v in (s['key'], s['name'])), None)
