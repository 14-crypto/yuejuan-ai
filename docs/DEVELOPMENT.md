# Development Guide

[简体中文](DEVELOPMENT_CN.md) | English

Code comments, UI text and commit messages in this repository are in Chinese.

## Code Layout

```
yuejuan-app/
  app.py               entry point: window (pywebview / WebView2), close confirmation, crash recovery
  core.py              application logic: settings, proxies, extension check, AI endpoint, logs, cleanup, diagnostics
  webapi.py            exposes core to the UI as a local JSON API
  ui/                  user interface, plain HTML / CSS / ES modules, no build step
  logstore.py          reads the logs of each platform into one format
  cleanup.py           deletes grading records
  aiconf.py            AI endpoint settings: input cleanup, key encryption, endpoint test
  extcheck.py, hub.py  detects whether the browser extension is installed
  diag.py              diagnostics export
  build.py             packaging script (PyInstaller)
  make_icon.py         draws the icon and generates the files used by the app, the extension and the README
  local.example.json   example of local build options; copy to local.json (not tracked)
  dev/                 tests
yuejuan-ext/           browser extension (Manifest V3)
xinjiaoyu/  zhixue/  haoyuejuan/  ai2k12/
  *_proxy.py           proxy: serves the panel script, downloads images, calls the model, writes logs
  *_grader.js          panel script: questions, answers, scoring rules, image capture, score entry
```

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

A proxy can be started on its own, for example `python zhixue/zhixue_proxy.py`. It uses the same settings and record folder as the app.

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
| `test_settings.py` | key encryption, settings migration, record folder, request forwarding | |
| `test_cleanup.py` | record cleanup | |
| `test_logstore.py` | log parsing | |
| `test_diag.py` | redaction in diagnostics | |
| `test_no_upload.py` | no outbound uploads, build checks | |
| `test_app_start.py` | startup checks | |
| `test_ext.py` | extension detection | Edge |
| `web_check.py` | user interface, about 300 checks | Edge |
| `panel_*_check.py` | panel scripts | Edge |
| `smoke_exe.py` | window: launch, close, crash recovery, second launch; add `--source` to test the source | ports 8760 and 8767 free |
| `smoke_sites_exe.py` `smoke_ai2k12_exe.py` `e2e_exe.py` | packaged exe | ports 8760 to 8769 free |
| `ai2k12/tests/run_all.py` | scoring rules and re-grading for Zhiyou Shiyan | Node.js |

`web_check.py` and `smoke_exe.py` accept `--only` to run selected parts.

## UI Conventions

Logs keep updating while grading is in progress, and the teacher may be reading them at the same time. When changing the UI:

- Polling updates only the nodes that changed, through `swap`, `setClass` and `when` in `lib.js`. Clicks, selections and scroll positions must not be interrupted.
- Text typed into the re-grade box must not be lost or saved to another student's record. Input is locked while switching records, and the record id is checked before saving.
- Changing scores and deleting data require confirmation that lists what will be affected.

## Adding a Platform

1. Create a folder and write a proxy and a panel script, using `ai2k12/` as a reference. The proxy provides `start()` and the routes `/ping`, `/grader.js`, `/v1/chat/completions` and `/log`. Endpoint URLs and keys are not written in the code; `aiconf.apply` passes them in at runtime.
2. Register it in `PLATFORMS` in `core.py`, `PLATFORMS` and the parser in `logstore.py`, and `PROXIES` in `build.py`.
3. Add the site and port to `manifest.json` and `inject.js` in `yuejuan-ext`.
4. Add sample data to `dev/fake_data.py` and write tests.
