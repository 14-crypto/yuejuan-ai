# 开发文档

简体中文 | [English](DEVELOPMENT.md)

## 代码结构

```
yuejuan-app/
  app.py               程序入口，创建窗口（pywebview / WebView2），处理关闭确认和网页崩溃恢复
  core.py              业务逻辑：设置、服务启停、扩展检测、AI 接口、阅卷日志、记录清理、诊断信息
  webapi.py            把 core 的方法以本机 JSON 接口的形式提供给界面
  ui/                  界面，原生 HTML / CSS / ES 模块，没有构建步骤
  sites.py             支持的阅卷平台
  siteserver.py        一个平台的本机服务：提供面板、下载答题图、批改、记录日志
  desk.py              “改卷”页的后台：放题目、整理给分表、归纳规则、试新规则
  questions.py         题目的存取和校验
  prepare.py           请模型识别题目、整理给分表、归纳规则
  grader.py            批改一份答卷，三种批法
  judge.py             由程序核对答案（数值、区间、几个值、文字）
  aicall.py            请求模型接口：重试、读取模型输出的 JSON
  docfiles.py          读取图片、PDF、Word、文本
  gridcount.py         按答题卡格子统计作文字数
  reclog.py            阅卷记录的写入
  logstore.py          读取各平台的日志并统一格式
  cleanup.py           清理阅卷记录
  aiconf.py            AI 接口设置：输入清理、密钥加密、接口测试
  extcheck.py, hub.py  检测浏览器扩展的安装状态
  diag.py              导出诊断信息
  build.py             打包脚本（PyInstaller）
  make_icon.py         绘制图标，生成软件、扩展和 README 使用的图标文件
  local.example.json   本地打包配置示例，复制为 local.json 后生效，不纳入版本管理
  dev/                 测试
panel/
  core.js              面板的界面和流程，各平台共用
  <平台>.js            适配器：取答题图、填分、提交
yuejuan-ext/           浏览器扩展（Manifest V3）
```

题目保存在阅卷记录文件夹的 `题目` 子目录中，一道题一个文件夹，包含 `题目.json` 和题目、答案的图片。

端口：

| 端口 | 用途 |
| :-- | :-- |
| 8760 | 浏览器扩展状态上报 |
| 8765 | 新教育 |
| 8766 | 智学网 |
| 8767 | 阅小二 |
| 8769 | 只有实验 |

界面使用随机端口，每次启动生成新的访问令牌。

## 运行

需要 Windows 10 或 11。项目使用 Python 3.13 开发和测试。

```powershell
pip install -r yuejuan-app/requirements-dev.txt
python yuejuan-app/app.py
```

设置环境变量 `YJ_DEBUG=1` 可以打开界面的开发者工具。

设置和阅卷记录保存在 `%LOCALAPPDATA%\AI阅卷助手`，从源码运行与打包版本共用。需要隔离时，用环境变量 `YJ_SETTINGS_DIR` 指定其他目录。阅卷记录包含学生信息，不要提交到仓库。

## 打包

```powershell
python yuejuan-app/build.py             # 按 local.json 打包
python yuejuan-app/build.py --public    # 发布版本，不带预设的接口地址
```

打包前后会检查源文件和 exe 中的所有字符串，发现疑似 API Key 的内容或 `local.json` 中 `never_ship` 指定的内容时中止。exe 只包含 Python 自带和已安装依赖中的动态库。

## 测试

测试脚本位于 `yuejuan-app/dev`，需要在 PowerShell 中运行，例如：

```powershell
python -X utf8 yuejuan-app/dev/test_settings.py
```

测试使用生成的数据（`fake_data.py`）和本机的模拟接口，不读取真实的设置和阅卷记录。

| 脚本 | 内容 | 依赖 |
| :-- | :-- | :-- |
| `test_grading.py` | 判分、三种批法的算分、模型输出的解析、读取文件、题目存取 | |
| `test_desk.py` | “改卷”页的后台、平台服务的接口 | 端口 18971 空闲 |
| `test_settings.py` | 密钥加密、设置迁移、记录目录、接口请求 | |
| `test_cleanup.py` | 清理阅卷记录 | |
| `test_logstore.py` | 日志解析 | |
| `test_diag.py` | 诊断信息脱敏 | |
| `test_no_upload.py` | 不向外部上传，打包检查 | |
| `test_app_start.py` | 启动检查 | |
| `test_ext.py` | 扩展检测 | Edge |
| `grade_check.py` | “改卷”页的界面，约 140 项 | Edge |
| `web_check.py` | 其余界面，约 330 项 | Edge |
| `panel_check.py` | 面板：四个平台的模拟评卷页，约 350 项 | Edge |
| `smoke_exe.py` | 窗口：启动、改卷、关闭、崩溃恢复、重复启动，加 `--source` 测源码 | 端口 8760、8767 空闲 |
| `smoke_sites_exe.py` `e2e_exe.py` | 打包后的 exe | 端口 8760 至 8769 空闲 |

`fake_ai.py` 是模拟的模型接口，`mock_sites.py` 是模拟的评卷页面。`web_shots.py` 为界面的各种状态截图，`readme_shots.py` 生成 README 的截图，所用数据均为虚构。

`web_check.py` 和 `smoke_exe.py` 支持用 `--only` 指定要运行的部分。

## 界面约定

批改过程中日志会持续更新，教师可能同时在查看或修改。修改界面时需要遵守：

- 轮询刷新只更新发生变化的节点，使用 `lib.js` 中的 `swap`、`setClass`、`when`，不打断点击、选中和滚动。
- 正在输入的框不能重画（会打断输入法），输入的内容不能因为后台的变化丢失。
- 回评输入框的内容不能写到其他学生的记录上。翻页期间锁定输入，提交前核对记录编号。
- 修改分数、删除数据等操作必须先确认，并列出影响范围。

面板填分、提交之前，都要先核对页面上仍然是同一份答卷。

## 批改约定

- 程序核对答案时，判对和判错都要有把握。没有把握的返回 `None`，由模型对照标准答案再判一次，仍不能确定的交给教师。负号、比号、大小写、空格都可能影响对错，不能为了少问一次模型而放宽比较。
- 模型称答卷空白或看不到图时，用带校验码的图核实（`grader.py` 的 `_anything`）。图没有送达的重新请求，不能记为 0 分。
- 不同考试的题块名称往往相同。选题时优先使用新建的题；间隔数日再用的题，开始前向教师确认。
- 教师已经填写的分数不能覆盖。

## 接入新平台

1. 在 `yuejuan-app/sites.py` 登记：名称、端口、允许的来源、答题图所在的域名。
2. 在 `panel/` 新建同名的 js，实现适配器：`info`（页面上是哪道题）、`paper`（当前这份和它的答题图）、`score`、`fill`、`submit`、`watch`（教师提交时通知）等，可参考 `haoyuejuan.js`。
3. 在 `yuejuan-app/logstore.py` 的 `PLATFORMS` 中登记。
4. 在 `yuejuan-ext` 的 `manifest.json` 和 `inject.js` 中加入对应的网址和端口。
5. 在 `dev/mock_sites.py` 中加入模拟页面，用 `panel_check.py` 测试。
