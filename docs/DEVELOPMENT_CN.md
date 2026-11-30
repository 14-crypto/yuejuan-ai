# 开发文档

简体中文 | [English](DEVELOPMENT.md)

## 代码结构

```
yuejuan-app/
  app.py               程序入口，创建窗口（pywebview / WebView2），处理关闭确认和网页崩溃恢复
  core.py              业务逻辑：设置、转发程序启停、扩展检测、AI 接口、阅卷日志、记录清理、诊断信息
  webapi.py            把 core 的方法以本机 JSON 接口的形式提供给界面
  ui/                  界面，原生 HTML / CSS / ES 模块，没有构建步骤
  logstore.py          读取各平台的日志并统一格式
  cleanup.py           清理阅卷记录
  aiconf.py            AI 接口设置：输入清理、密钥加密、接口测试
  extcheck.py, hub.py  检测浏览器扩展的安装状态
  diag.py              导出诊断信息
  build.py             打包脚本（PyInstaller）
  make_icon.py         绘制图标，生成软件、扩展和 README 使用的图标文件
  local.example.json   本地打包配置示例，复制为 local.json 后生效，不纳入版本管理
  dev/                 测试
yuejuan-ext/           浏览器扩展（Manifest V3）
xinjiaoyu/  zhixue/  haoyuejuan/  ai2k12/
  *_proxy.py           转发程序：提供面板脚本、下载答题图、请求模型接口、记录日志
  *_grader.js          面板脚本：题目、答案、评分规则，以及取图、填分、提交
```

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

转发程序可以单独启动，例如 `python zhixue/zhixue_proxy.py`，同样使用软件的设置和记录目录。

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
| `test_settings.py` | 密钥加密、设置迁移、记录目录、接口转发 | |
| `test_cleanup.py` | 清理阅卷记录 | |
| `test_logstore.py` | 日志解析 | |
| `test_diag.py` | 诊断信息脱敏 | |
| `test_no_upload.py` | 不向外部上传，打包检查 | |
| `test_app_start.py` | 启动检查 | |
| `test_ext.py` | 扩展检测 | Edge |
| `web_check.py` | 界面，约 300 项 | Edge |
| `panel_*_check.py` | 面板脚本 | Edge |
| `smoke_exe.py` | 窗口：启动、关闭、崩溃恢复、重复启动，加 `--source` 测源码 | 端口 8760、8767 空闲 |
| `smoke_sites_exe.py` `smoke_ai2k12_exe.py` `e2e_exe.py` | 打包后的 exe | 端口 8760 至 8769 空闲 |
| `ai2k12/tests/run_all.py` | 只有实验的判分规则和回评 | Node.js |

`web_check.py` 和 `smoke_exe.py` 支持用 `--only` 指定要运行的部分。

## 界面约定

批改过程中日志会持续更新，教师可能同时在查看。修改界面时需要遵守：

- 轮询刷新只更新发生变化的节点，使用 `lib.js` 中的 `swap`、`setClass`、`when`，不打断点击、选中和滚动。
- 回评输入框的内容不能丢失，也不能写到其他学生的记录上。翻页期间锁定输入，提交前核对记录编号。
- 修改分数、删除数据等操作必须先确认，并列出影响范围。

## 接入新平台

1. 新建目录，参考 `ai2k12/` 编写转发程序和面板脚本。转发程序需要实现 `start()`，以及 `/ping`、`/grader.js`、`/v1/chat/completions`、`/log` 四个接口。接口地址和密钥不写在代码中，运行时由 `aiconf.apply` 传入。
2. 在 `core.py` 的 `PLATFORMS`、`logstore.py` 的 `PLATFORMS` 和解析函数、`build.py` 的 `PROXIES` 中登记。
3. 在 `yuejuan-ext` 的 `manifest.json` 和 `inject.js` 中加入对应的网址和端口。
4. 在 `dev/fake_data.py` 中补充测试数据，并添加测试。
