# ZTP 一体化开局工具

H3C 交换机零配置部署（ZTP）桌面工具：Windows PC 内置 TFTP / DHCP / HTTP 服务，
配合汇聚交换机 DHCP，让新设备上电后自动拉取引导脚本、配置与版本文件完成开局，
再通过 SSH 自动回采配置做漏刷比对。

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
