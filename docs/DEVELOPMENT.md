# Development Guide

[简体中文](DEVELOPMENT_CN.md) | English

Code comments, UI text and commit messages in this repository are in Chinese.

## Code Layout

```
yuejuan-app/
  app.py               entry point: window (pywebview / WebView2), close confirmation, crash recovery
  core.py              application logic: settings, services, extension check, AI endpoint, logs, cleanup, diagnostics
  webapi.py            exposes core to the UI as a local JSON API
  ui/                  user interface, plain HTML / CSS / ES modules, no build step
  sites.py             supported marking platforms
  siteserver.py        local service of a platform: serves the panel, downloads images, grades, writes logs
  desk.py              backend of the Grading page: questions, marking schemes, deriving and trying rules
  questions.py         storage and validation of questions
  prepare.py           asks the model to recognize questions, draft marking schemes and derive rules
  grader.py            grades one paper, three methods
  judge.py             checks answers in code: numbers, intervals, sets of values, text
  aicall.py            calls the model endpoint: retries, reading JSON written by the model
  docfiles.py          reads images, PDF, Word and text
  gridcount.py         counts essay words by the answer grid
  reclog.py            writes grading records
  logstore.py          reads the logs of each platform into one format
  cleanup.py           deletes grading records
  aiconf.py            AI endpoint settings: input cleanup, key encryption, endpoint test
  extcheck.py, hub.py  detects whether the browser extension is installed
  diag.py              diagnostics export
  build.py             packaging script (PyInstaller)
  make_icon.py         draws the icon and generates the files used by the app, the extension and the README
  local.example.json   example of local build options; copy to local.json (not tracked)
  dev/                 tests
panel/
  core.js              interface and flow of the panel, shared by all platforms
  <platform>.js        adapter: image capture, score entry, submission
yuejuan-ext/           browser extension (Manifest V3)
```

Questions are kept in the `题目` folder inside the record folder. Each question has its own folder with `题目.json` and the images of the question and the answer.

Ports:

| Port | Used by |
| :-- | :-- |
| 8760 | extension status reports |
| 8765 | Xinjiaoyu |
| 8766 | Zhixue |
| 8767 | Yuexiao'er |
| 8769 | Zhiyou Shiyan |

The UI uses a random port with a new access token on every launch.

## Running

Windows 10 or 11 is required. The project is developed and tested with Python 3.13.

```powershell
pip install -r yuejuan-app/requirements-dev.txt
python yuejuan-app/app.py
```

Set `YJ_DEBUG=1` to enable the developer tools of the UI.

Settings and grading records are kept in `%LOCALAPPDATA%\AI阅卷助手` and shared between source runs and packaged builds. Set `YJ_SETTINGS_DIR` to use a different folder. Records contain student information and must not be committed.

## Packaging

```powershell
python yuejuan-app/build.py             # build with local.json
python yuejuan-app/build.py --public    # release build, no preset endpoint
```

The build checks source files and every string in the exe, and stops if it finds anything that looks like an API key or matches `never_ship` in `local.json`. Only libraries from Python and its installed packages are bundled.

## Tests

Tests are in `yuejuan-app/dev` and have to be run from PowerShell:

```powershell
python -X utf8 yuejuan-app/dev/test_settings.py
```

They use generated data (`fake_data.py`) and a local mock endpoint, and do not read real settings or records.

| Script | Covers | Requires |
| :-- | :-- | :-- |
| `test_grading.py` | answer checking, scoring of the three methods, parsing of model output, file reading, question storage | |
| `test_desk.py` | backend of the Grading page, service API | port 18971 free |
| `test_settings.py` | key encryption, settings migration, record folder, requests | |
| `test_cleanup.py` | record cleanup | |
| `test_logstore.py` | log parsing | |
| `test_diag.py` | redaction in diagnostics | |
| `test_no_upload.py` | no outbound uploads, build checks | |
| `test_app_start.py` | startup checks | |
| `test_ext.py` | extension detection | Edge |
| `grade_check.py` | Grading page, about 140 checks | Edge |
| `web_check.py` | the rest of the user interface, about 330 checks | Edge |
| `panel_check.py` | panel on mock pages of the four platforms, about 350 checks | Edge |
| `smoke_exe.py` | window: launch, grading, close, crash recovery, second launch; add `--source` to test the source | ports 8760 and 8767 free |
| `smoke_sites_exe.py` `e2e_exe.py` | packaged exe | ports 8760 to 8769 free |

`fake_ai.py` is a mock model endpoint and `mock_sites.py` provides mock marking pages. `web_shots.py` captures every state of the interface and `readme_shots.py` produces the README screenshots, both from fabricated data.

`web_check.py` and `smoke_exe.py` accept `--only` to run selected parts.

## UI Conventions

Logs keep updating while grading is in progress, and the teacher may be reading or editing at the same time. When changing the UI:

- Polling updates only the nodes that changed, through `swap`, `setClass` and `when` in `lib.js`. Clicks, selections and scroll positions must not be interrupted.
- A field being typed in must not be redrawn, which would break input methods, and its text must not be lost when the backend changes.
- Text typed into the re-grade box must not be saved to another student's record. Input is locked while switching records, and the record id is checked before saving.
- Changing scores and deleting data require confirmation that lists what will be affected.

Before filling in or submitting a score, the panel checks that the page still shows the same paper.

## Grading Conventions

- When answers are checked by the program, both "right" and "wrong" must be certain. Anything else returns `None`: the model compares it with the reference answer once more, and the teacher decides if it is still unclear. Minus signs, ratio signs, letter case and spaces can all matter, so the comparison must not be loosened to save a request.
- When the model reports a blank paper or says it cannot see the image, the claim is verified with an image that carries a check code (`_anything` in `grader.py`). If the image was not delivered, the request is repeated. It must not be scored 0.
- Question blocks usually have the same names in every exam. Newly added questions take priority, and a question that has not been used for several days requires confirmation from the teacher before grading starts.
- A score entered by the teacher must not be overwritten.

## Adding a Platform

1. Register it in `yuejuan-app/sites.py`: name, port, allowed origins and the hosts of answer sheet images.
2. Add a js file with the same name in `panel/` and implement the adapter: `info` (which question is on the page), `paper` (the current paper and its images), `score`, `fill`, `submit`, `watch` (called when the teacher submits) and so on. See `haoyuejuan.js` for an example.
3. Register it in `PLATFORMS` in `yuejuan-app/logstore.py`.
4. Add the site and port to `manifest.json` and `inject.js` in `yuejuan-ext`.
5. Add a mock page to `dev/mock_sites.py` and test it with `panel_check.py`.
