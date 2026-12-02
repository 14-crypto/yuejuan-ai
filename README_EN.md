<div align="center">

<img src="docs/img/logo.png" width="120" alt="AI Grading Assistant">

# AI Grading Assistant

[![Release](https://img.shields.io/github/v/release/14-crypto/yuejuan-ai?label=release)](https://github.com/14-crypto/yuejuan-ai/releases)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4)](https://github.com/14-crypto/yuejuan-ai/releases)
[![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![WebView2](https://img.shields.io/badge/WebView2-pywebview-0F9D58)](https://pywebview.flowrl.com/)
[![Extension](https://img.shields.io/badge/Extension-Manifest%20V3-F4B400)](yuejuan-ext)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue)](LICENSE)

**LLM-based grading for online exam-marking platforms**

[简体中文](README.md) | English

</div>

## Overview

AI Grading Assistant is a Windows desktop app that works together with a browser extension. It grades written answers with a large language model directly on the marking page of online exam platforms, and fills the score back into the page.

Teachers put in the question and the reference answer. The model recognizes the question and drafts a marking scheme, which the teacher reviews and edits before grading starts. While grading, the app derives rules from the papers whose scores the teacher changed, so that later papers follow the teacher's standard.

It is made for teachers. Unzip and run; Python is not required. You bring your own model endpoint, which can be any OpenAI-compatible API that accepts images. The supported platforms are used by schools in China, and the interface is in Chinese.

![Grading](docs/img/grade.png)

<div align="center"><sub>All questions, students and scores in the screenshots are test data</sub></div>

## Important Notice

Please read the following before use:

- Accuracy: the model makes mistakes, and the teacher's review is final. Grade a batch in semi-automatic mode first, and switch to fully automatic only after checking the results.
- Submission: fully automatic mode submits scores on the platform.
- Student data: questions, answers and answer sheet images are sent to the model endpoint you configure. Answer sheets are personal information, so check your school's policy before using a third-party API.
- Platform rules: this project is not affiliated with any marking platform or model provider. Use it only where the platform and your school allow it. Some features may stop working when a platform changes its pages.

## Supported Platforms

| Platform | Semi-auto | Full-auto | Re-grade |
| :-- | :-: | :-: | :-: |
| Xinjiaoyu (新教育) | ✓ | ✓ | |
| Zhixue (智学网) | ✓ | ✓ | |
| Yuexiao'er (阅小二) | ✓ | ✓ | |
| Zhiyou Shiyan (只有实验) | ✓ | ✓ | ✓ |

- Semi-auto: the score is filled in and the teacher submits it.
- Full-auto: the score is filled in and submitted. Grading pauses on answers that cannot be decided.
- Re-grade: change a score in the app's grading log, and the panel goes back to the platform and updates it.

Questions come from the teacher and can be of any subject. There are three ways of grading. The model picks one for each question, and it can be changed by hand:

| Method | Used for | How it works |
| :-- | :-- | :-- |
| By points | worked solutions, source-based and short answers | each point is judged separately and the program adds them up; final results can be checked by the program |
| Blanks | fill-in-the-blank, dictation | the model only transcribes, and the program checks against the answer key |
| By level | essays, open-ended answers | a level is chosen first, then a score within it; word count and typo deductions are calculated by the program |

## Features

- Questions and answers can be screenshots, photos, PDF, Word or text; every question on a full paper is recognized
- Reference answers become an editable marking scheme with the total checked; the model can draft one when there is none
- Rules are derived from papers whose scores the teacher changed, and can be tried out on the same papers
- Illegible or undecidable answers are flagged for manual review
- Papers reported as blank are verified again, so an image lost by the endpoint is not scored 0
- Grading log separated by exam and question, with the original sheet, score and comments side by side, plus search, filters and keyboard navigation
- Built-in endpoint test that checks whether the model can read images
- Questions and records are stored locally and can be cleaned up by platform and date

## Screenshots

| Choosing questions | Marking scheme |
| :-: | :-: |
| ![Choosing questions](docs/img/pick.png) | ![Marking scheme](docs/img/table.png) |
| **Deriving rules** | **Grading panel** |
| ![Deriving rules](docs/img/rules.png) | ![Grading panel](docs/img/panel.png) |
| **Grading log** | **Settings** |
| ![Grading log](docs/img/logs.png) | ![Settings](docs/img/settings.png) |

## Getting Started

### Requirements

- Windows 10 or Windows 11
- Microsoft Edge or Google Chrome
- An OpenAI-compatible model endpoint that accepts images

### Installation

1. Download the zip from [Releases](https://github.com/14-crypto/yuejuan-ai/releases) and extract it to a permanent folder.
2. Run `AI阅卷助手.exe`. The program is not code-signed. If SmartScreen appears, click "More info", then "Run anyway".
3. Choose the platform on the Grading page (改卷). On the Settings page (设置), enter the endpoint URL, API key and model, click Test (测试), and save once it passes.
4. Open the Browser Extension page (浏览器扩展) and follow the steps to load the extension.

### Usage

1. Put a question on the Grading page (改卷) and choose which ones to grade.
2. Put in the reference answer and check the marking scheme.
3. Click Start (启动) and open or refresh the marking page. The grading panel appears on it.
4. Grade a few papers in semi-auto mode (半自动), go back to the Grading page to refine the rules, then grade the rest.

## Configuration

| Option | Description |
| :-- | :-- |
| Endpoint URL | Up to and including the version, such as `https://api.example.com/v1` or `https://api.example.com/api/v3`. `/v1` is added when omitted |
| API key | Encrypted with Windows DPAPI and stored locally. Only the current Windows account can decrypt it |
| Model | Must accept images. Can be picked from the list returned by the endpoint |
| Record location | `%LOCALAPPDATA%\AI阅卷助手\阅卷记录` by default |

## How It Works

The browser extension injects the panel script into the marking page. The panel talks to the app on `127.0.0.1`. The app downloads the answer sheet image, sends it to the model endpoint together with the question and the marking scheme, works out the score, writes it to a local log and returns it to the page. Questions, answers and the key stay in the app and never reach the web page.

There is no server side and no telemetry. The app contacts only two places: the model endpoint you configure, and the marking platform's answer sheet images.

## Project Structure

```
yuejuan-ai/
├── yuejuan-app/     desktop app
│   ├── ui/          user interface
│   └── dev/         tests
├── yuejuan-ext/     browser extension
├── panel/           panel on the marking page
└── docs/            documentation
```

## Build from Source

```powershell
git clone https://github.com/14-crypto/yuejuan-ai.git
cd yuejuan-ai
pip install -r yuejuan-app/requirements-dev.txt

python yuejuan-app/app.py      # run
python yuejuan-app/build.py    # package into dist/
```

See the [development guide](docs/DEVELOPMENT.md) for the code layout, tests and how to add a platform.

## Roadmap

- [ ] Support more platforms

## Contributing

[Issues](https://github.com/14-crypto/yuejuan-ai/issues) and pull requests are welcome.

When reporting a problem, you can attach the diagnostics exported from the Settings page. Do not upload students' answer sheets, names, exam numbers or API keys.

## Acknowledgements

- [pywebview](https://github.com/r0x0r/pywebview)
- [Python.NET](https://github.com/pythonnet/pythonnet)
- [Pillow](https://github.com/python-pillow/Pillow)
- [NumPy](https://github.com/numpy/numpy)
- [PyInstaller](https://github.com/pyinstaller/pyinstaller)

## License

Released under the [GPL-3.0](LICENSE) license.
