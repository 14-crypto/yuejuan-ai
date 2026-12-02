<div align="center">

<img src="docs/img/logo.png" width="120" alt="AI 阅卷助手">

# AI 阅卷助手

[![Release](https://img.shields.io/github/v/release/14-crypto/yuejuan-ai?label=release)](https://github.com/14-crypto/yuejuan-ai/releases)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4)](https://github.com/14-crypto/yuejuan-ai/releases)
[![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![WebView2](https://img.shields.io/badge/WebView2-pywebview-0F9D58)](https://pywebview.flowrl.com/)
[![Extension](https://img.shields.io/badge/Extension-Manifest%20V3-F4B400)](yuejuan-ext)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue)](LICENSE)

**网上阅卷平台的 AI 批改工具**

简体中文 | [English](README_EN.md)

</div>

## 简介

AI 阅卷助手是一个 Windows 桌面软件，配合浏览器扩展，在网上阅卷平台的评卷页面里调用大模型批改主观题，并把分数填回页面。

教师把题目和参考答案放进软件，模型识别题目、整理出给分表，教师核对修改后即可开始批改。批改过程中，软件会根据教师改过分数的答卷归纳评分规则，逐步贴近教师的给分尺度。

软件面向一线教师，解压后直接运行，不需要安装 Python。模型接口由使用者自己配置，兼容 OpenAI 格式、支持图片输入即可。

![改卷](docs/img/grade.png)

<div align="center"><sub>截图中的试题、学生和分数均为测试数据</sub></div>

## 重要说明

使用前请阅读以下内容：

- 评分结果：模型会出现误判，成绩以教师复核为准。建议先用半自动模式批改一部分，确认效果后再切换到全自动。
- 自动提交：全自动模式会直接在阅卷平台上提交分数。
- 学生信息：题目、答案和答题图会发送到使用者配置的模型接口。答题图属于学生个人信息，使用第三方接口前请确认学校的相关规定。
- 平台规则：本项目与各阅卷平台、模型服务商没有关联，请在平台和学校允许的范围内使用。平台页面改版后，部分功能可能暂时失效。

## 支持的平台

| 平台 | 半自动 | 全自动 | 回评 |
| :-- | :-: | :-: | :-: |
| 新教育 | ✓ | ✓ | |
| 智学网 | ✓ | ✓ | |
| 阅小二 | ✓ | ✓ | |
| 只有实验 | ✓ | ✓ | ✓ |

- 半自动：评分后填入分数框，由教师确认提交。
- 全自动：填分后自动提交，遇到无法确定的答卷会暂停等待处理。
- 回评：在软件的阅卷日志里修改分数，由面板回到平台完成改分。

题目由教师自己放入，不限学科。支持三种批法，由模型根据题目选择，可以手动更换：

| 批法 | 适用题型 | 说明 |
| :-- | :-- | :-- |
| 按给分点 | 解答题、材料题、简答题 | 逐个给分点判分，总分由程序相加；最后结果可由程序核对 |
| 填空 | 填空、默写 | 模型只转写作答内容，对错由程序按标准答案判定 |
| 按等级 | 作文、开放论述 | 先定档再给分，字数、错别字等加减分由程序计算 |

## 功能特性

- 题目和答案支持截图、照片、PDF、Word 和文字，整张试卷可自动识别出每道题
- 参考答案自动整理为给分表，逐格可改，自动核对合计；没有答案时可由模型先拟一份
- 根据教师改过分数的答卷归纳评分规则，并可用这些答卷验证新规则
- 字迹不清或无法判定的答卷单独标记，等待人工处理
- 模型判断为空白的答卷会再次核实，接口丢失图片时不会误判为 0 分
- 阅卷日志按考试和题目分开，原卷与得分、评语对照查看，支持搜索、筛选和快捷键翻页
- 内置接口测试，可检查模型是否支持识图
- 题目和阅卷记录保存在本机，可按平台和日期清理

## 界面预览

| 选择要批改的题 | 整理给分表 |
| :-: | :-: |
| ![选题](docs/img/pick.png) | ![给分表](docs/img/table.png) |
| **归纳评分规则** | **阅卷面板** |
| ![归纳规则](docs/img/rules.png) | ![面板](docs/img/panel.png) |
| **阅卷日志** | **设置** |
| ![阅卷日志](docs/img/logs.png) | ![设置](docs/img/settings.png) |

## 快速开始

### 环境要求

- Windows 10 或 Windows 11
- Microsoft Edge 或 Google Chrome
- 支持图片输入的大模型接口（兼容 OpenAI 格式）

### 安装

1. 从 [Releases](https://github.com/14-crypto/yuejuan-ai/releases) 下载压缩包，解压到固定的目录。
2. 运行 `AI阅卷助手.exe`。程序没有数字签名，如果出现“Windows 已保护你的电脑”，点击“更多信息”，再点击“仍要运行”。
3. 在“改卷”页选择阅卷平台；在“设置”页填写接口地址、API Key 和模型，点击“测试”，通过后保存。
4. 打开“浏览器扩展”页，按页面上的步骤在浏览器中加载扩展。

### 使用

1. 在“改卷”页放入题目，选择要批改的题。
2. 放入参考答案和评分细则，核对整理出的给分表。
3. 点击“启动”，打开或刷新阅卷平台的评卷页面，页面上会出现批改面板。
4. 先用半自动批改几份，再回到“改卷”页完善规则，之后正常批改。

更详细的操作说明和常见问题见[使用说明](yuejuan-app/使用说明.txt)。

## 配置

| 项目 | 说明 |
| :-- | :-- |
| 接口地址 | 填到版本号为止，例如 `https://api.example.com/v1`、`https://api.example.com/api/v3`。省略 `/v1` 时自动补全 |
| API Key | 使用 Windows DPAPI 加密后保存在本机，仅当前 Windows 账户可以解密 |
| 模型 | 需要支持图片输入，可从接口返回的模型列表中选择 |
| 阅卷记录位置 | 默认为 `%LOCALAPPDATA%\AI阅卷助手\阅卷记录` |

## 工作原理

浏览器扩展把面板脚本注入评卷页面，面板通过 `127.0.0.1` 与本机软件通信。软件下载答题图，把题目、给分表和答题图一起发给模型接口，按批法算出分数，写入本地日志并返回页面。题目、答案和密钥只在软件里，不会出现在网页中。

软件没有服务端，也不收集使用数据，对外只访问两处：使用者配置的模型接口，以及阅卷平台上的答题图。

## 项目结构

```
yuejuan-ai/
├── yuejuan-app/     桌面软件
│   ├── ui/          界面
│   └── dev/         测试
├── yuejuan-ext/     浏览器扩展
├── panel/           评卷页面上的面板
└── docs/            文档
```

## 从源码构建

```powershell
git clone https://github.com/14-crypto/yuejuan-ai.git
cd yuejuan-ai
pip install -r yuejuan-app/requirements-dev.txt

python yuejuan-app/app.py      # 运行
python yuejuan-app/build.py    # 打包到 dist/
```

代码结构、测试方法和接入新平台的步骤见[开发文档](docs/DEVELOPMENT_CN.md)。

## 开发计划

- [ ] 支持更多阅卷平台

## 参与贡献

欢迎提交 [Issue](https://github.com/14-crypto/yuejuan-ai/issues) 和 Pull Request。

反馈问题时可以附上“设置”页导出的诊断信息。请不要上传学生的答题图、姓名、考号和 API Key。

## 致谢

- [pywebview](https://github.com/r0x0r/pywebview)
- [Python.NET](https://github.com/pythonnet/pythonnet)
- [Pillow](https://github.com/python-pillow/Pillow)
- [NumPy](https://github.com/numpy/numpy)
- [PyInstaller](https://github.com/pyinstaller/pyinstaller)

## 许可证

本项目基于 [GPL-3.0](LICENSE) 许可证开源。
