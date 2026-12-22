# ZTP 一体化开局工具

H3C 交换机零配置部署（ZTP）桌面工具：Windows PC 内置 TFTP / DHCP / HTTP 服务，
配合汇聚交换机 DHCP，让新设备上电后自动拉取引导脚本、配置与版本文件完成开局，
再通过 SSH 自动回采配置做漏刷比对。

## 下载即用（不需要构建）

不是开发者、只想直接用的话，**不要下「Code → Download ZIP」**（那是源码，里面没有 exe），
请到 Releases 页下载打包好的目录包：

- GitHub：https://github.com/1582502148-bot/ztp/releases/latest
- Gitee：https://gitee.com/fan-the-young/ztp/releases

下载 `ZTP_Tool.zip` → 解压到任意可写目录 → 双击 `ZTP_Tool.exe`。
整个文件夹要保持完整（`ZTP_Tool.exe` 与 `_internal\` 不能分开），首次运行会自动创建
`configuration\ scripts\ version\ logs\`。当前版本号在窗口右上角显示。

## 环境要求

- Windows 10 / 11
- Python 3.12 或 3.13（打包用 PyInstaller 6.x）
- 管理员权限（TFTP 绑定 UDP 69、DHCP 绑定 UDP 67、SSH 回采）

## 快速开始

```bat
pip install -r requirements.txt
python ztp_integrated_tool.py
```

启动后按「工作台 → 部署预检」逐项确认（端口占用、option66/67、配置与版本文件是否齐备），
再启动 TFTP 服务。交换机侧配置见 `docs/ZTP_A方案_实施清单.md`。

## 目录结构

```
ztp_integrated_tool.py      主程序（tkinter GUI，侧边栏 10 页）
ztp_script_integration.py   设备侧引导脚本生成
ztp_script.py               设备侧执行脚本模板
auto_recall.py              自动回采引擎（SSH 就绪探测 + 并发闸门）
ztp_recall.py               配置回采与 diff 比对
netconf_client.py           NETCONF 通道
comware.py                  H3C Comware CLI 解析
http_server.py              内置 HTTP 文件服务
ZTP_Integrated_Tool_optimized.spec   PyInstaller 打包配置
hooks/                      PyInstaller 钩子（paramiko）
assets/                     图标
docs/                       文档
tests/                      回归冒烟（21 套）
scripts/ configuration/ version/ logs/   运行时目录（内容不入库）
```

## 打包

```bat
python -m pip install pyinstaller packaging
python -m PyInstaller ZTP_Integrated_Tool_optimized.spec --noconfirm
```

产物在 `dist/ZTP_Integrated_Tool.exe`；exe 所在目录即 TFTP 根目录，
`scripts/ configuration/ version/ logs/` 会自动创建。

## v2 桌面版（pywebview + FastAPI + Vue3）

v2 与 v1 并存：v1 是 tkinter 单文件，v2 是「FastAPI 后端 + pywebview 窗口 + Vue3 前端」，
后端只监听 `127.0.0.1`，前端产物由后端静态托管。

```bat
:: 1. 依赖（v1 用 requirements.txt，v2 用 requirements-v2.txt）
pip install -r requirements-v2.txt

:: 2. 前端必须先构建：v2/frontend/dist 不入库，不构建会打出白屏
cd v2\frontend
npm install
npm run build
cd ..\..

:: 3. 源码运行
python v2\desktop.py            :: 桌面窗口
python v2\desktop.py --debug    :: 打开 devtools
python v2\desktop.py --browser  :: 直接用系统浏览器（不启 pywebview）

:: 4. 打包（onedir，产物是整个文件夹）
python -m PyInstaller v2\build.spec --noconfirm
```

产物在 `dist/ZTP_Tool/`，`ZTP_Tool.exe` 必须连同 `_internal\` 一起分发。
数据目录是 **exe 同目录**（首次运行自动创建 `configuration/ scripts/ version/ logs/`），
所以分发前不要把带现场数据的 `ztp_config.json` 打进包里。

### Windows 首次运行注意

桌面窗口用 pywebview 的 EdgeChromium 后端，底层是 pythonnet + .NET Framework，两个环境问题会让
窗口起不来（只弹「Failed to resolve Python.Runtime.Loader.Initialize from …Python.Runtime.dll」）：

- **zip 的「来自网络」标记**：浏览器下载的 zip 用资源管理器「全部解压缩」会把 Zone.Identifier
  传播到每个文件，.NET 拒绝加载 `_internal\pythonnet\runtime\Python.Runtime.dll`。
  程序启动时会自动删掉这些标记（等效 `Unblock-File`），无需手动处理；
- **安装路径含中文**：clr_loader 0.2.x 的 netfx 垫片按系统 ANSI 代码页转换路径，中文路径必然加载失败。
  程序会把运行库复制到 `%ProgramData%\ZTP\rt` 后再加载，但仍建议分发到 `D:\ZTP_Tool` 这类纯英文路径；
- **.NET Framework 4.7.2+**（Win10 1803 / Win11 默认满足）：启动前会检测，缺失时弹窗引导安装 4.8。

仍失败时可查 exe 同目录 `logs\desktop_error.log`，并会自动转用系统浏览器（TFTP/DHCP 与开局、回采
照常运行，但设备导入/导出等依赖原生文件对话框的操作不可用）。

### 自动构建与在线更新

`.github/workflows/build-v2.yml` 在推 `v*` 标签时自动：构建前端 → PyInstaller 打包 →
压缩为 `ZTP_Tool.zip` → 上传到该标签的 GitHub Release，并同步一份到 Gitee 发行版。

要让 Gitee 自动同步生效，需在 GitHub 仓库 **Settings → Secrets and variables → Actions**
新增仓库 Secret `GITEE_TOKEN`：去 Gitee「设置 → 私人令牌」生成一个，权限勾 `projects`。
没配这个 Secret 时工作流仍会正常出 GitHub 包，只是跳过 Gitee 同步。

程序内「检查更新」直接读 GitHub Release，因此发版时需满足：

- 标签版本高于程序内版本号（`v2/backend/__init__.py` 的 `VERSION`，当前 `1.0.6`）；
- Release 资产里要有名字含 `ztp_tool` 的 zip（`ZTP_Tool.zip`），解压后含
  `ZTP_Tool.exe` 与 `_internal/`；
- 仓库需为公开，否则匿名查询 Release 会 404。

程序启动后会静默检查一次更新（打包版才会弹窗提示，源码运行只检查不替换）。
更新源按 **Gitee → GitHub** 顺序尝试（Gitee 为主源，国内直连更稳），Gitee 没发版或不可用时自动改用 GitHub Releases；
因此想让用户优先走 Gitee，需要把 `ZTP_Tool.zip` 同样上传到 Gitee 的「发行版」。

源码方式运行只能检查更新、不能自动替换：自动替换仅对打包后的 exe 生效。

## 回归测试

```bat
python tests\_smoke_v99f_monitor_popout.py
python auto_recall.py
```

`tests/` 下每个 `_smoke_*.py` 可独立运行，退出码 0 为通过。
`tests/legacy/` 存放历史探针用例，不参与门禁。

## 数据与安全

以下内容已在 `.gitignore` 中排除，不会进入仓库：

- `ztp_config.json`（含设备 SN、型号、现场 IP）
- `configuration/` 与 `scripts/`（含设备配置，可能有明文口令）
- `version/`（数百 MB 固件）
- `logs/`、`recall_config.json`、`ZTP_Standalone_Package/`

首次使用请复制 `ztp_config.example.json` 为 `ztp_config.json` 再填写。

## 行尾约定

`ztp_integrated_tool.py` 为纯 CRLF；`ztp_recall.py`、`auto_recall.py`、`netconf_client.py`
为 LF。已写入 `.gitattributes`，请勿用编辑器全局转换。
