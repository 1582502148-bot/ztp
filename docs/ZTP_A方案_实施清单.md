# ZTP A 方案实施清单（交换机发地址 + PC 纯文件服务器）

适用场景：汇聚交换机自身当 DHCP 服务器为下联新设备分配地址，
PC 只跑 TFTP 服务下发 `ztp_script.py` / 配置文件 / 版本文件，不发地址。

本环境实测 IP：PC（TFTP 服务器）= **192.168.253.251**。

---

## 一、网络拓扑（推荐：设备与 PC 同网段，零路由）

```
PC（运行本工具，TFTP 服务器）   固定 IP = 192.168.253.251
        ▲
        │  同网段 192.168.253.0/24，设备可直接 TFTP，无需路由
        │
汇聚交换机（DHCP 服务器 + 网关 192.168.253.1）
        │
        ▼
新设备（待 ZTP）拿到 192.168.253.x 地址，
向 192.168.253.251 的 TFTP 根目录拉取文件
```

TFTP 根目录 = 工具 exe 所在目录（如 `E:\ZTP2\tftp_root\dist`）。
工具启动会自动建好 `scripts/`、`configuration/`、`version/`、`logs/`。
**不要手动改工具里的「TFTP 根目录」字段。**

> 若坚持让设备用独立网段（如 192.168.2.0/24），见第三节跨网段说明。

---

## 二、交换机配置（设备与 PC 同网段，已修正 bootfile 名称）

```
# 设备侧接口（下联新设备的口，默认 VLAN 1 即可）
interface Vlan-interface1
 ip address 192.168.253.1 24

# 开启 DHCP
dhcp enable

# 地址池（与 PC 同网段 192.168.253.0/24）
dhcp server ip-pool ztp
 network 192.168.253.0 mask 255.255.255.0
 gateway-list 192.168.253.1
 tftp-server ip-address 192.168.253.251
 bootfile-name scripts/ztp_script.py
 dns-list 8.8.8.8
```

> 关键修正点（原配置会失败）：
> - `bootfile-name` 必须是 `scripts/ztp_script.py`，**不是** `ztp_script.py`。
>   工具把引导脚本写在 `<根目录>/scripts/ztp_script.py`，设备按相对根目录去找。
> - `tftp-server ip-address` 必须 = PC 的实际 TFTP 服务 IP（本环境 192.168.253.251）。

---

## 三、跨网段说明（仅当你让设备用独立网段时才需要）

若设备地址池用别的网段（如 192.168.2.0/24），而 PC 仍在 192.168.253.0/24：
设备（192.168.2.x，网关 192.168.2.1）要 TFTP 192.168.253.251 必须经交换机三层转发，
而交换机仅有 `Vlan-interface1 = 192.168.2.1` 时**没有到 192.168.253.0/24 的接口**，会不通。

解决（二选一）：
- 方案甲（推荐）：把设备也放 `192.168.253.0/24`（即第二节配置），同网段零路由。
- 方案乙：给交换机再加一个管理 SVI 直连 192.168.253.0/24，例如
  `interface Vlan-interface100 / ip address 192.168.253.1 24`（注意与 PC 同段不冲突的地址），
  使交换机路由可达 192.168.253.251。

---

## 四、工具侧前置检查（PC，生成脚本前必做）

1. **PC 固定 IP = 192.168.253.251**（与交换机 `tftp-server` 完全一致）。
2. 打开工具 → DHCP/TFTP 页：**【TFTP服务器(option66)】必须显式填 `192.168.253.251`**。
   ⚠️ 不能留空！留空时脚本里的 `FILE_SERVER_IP` 会回退烤成 `192.168.1.10`，
   导致设备拉配置/版本 404。（代码：`_get_tftp_server_ip()` 回退逻辑）
3. 【启动文件(option67)】保持 `scripts/ztp_script.py`（默认即正确，勿改）。
4. **启动 TFTP 服务**；**不要启动内置 DHCP**（交换机才是 DHCP 服务器，
   内置 DHCP 开着会和交换机抢地址）。
5. 生成脚本（落到 `scripts/`）、生成各设备配置（落到 `configuration/`）、
   把版本 `.ipe` 放进 `version/`。

---

## 五、验证步骤

- 新设备上电，观察设备 `display logbuffer` 与工具 TFTP 日志，确认依次拉到：
  1. `scripts/ztp_script.py`
  2. `configuration/<SN>.cfg`
  3. `version/<file>.ipe`
  4. 应用配置并升级、写入 `end_<SN>.cfg` 防复用
- 卡在第 1 步：检查交换机 `bootfile-name` 是否 `scripts/ztp_script.py`、
  `tftp-server` 是否 `192.168.253.251`、PC TFTP 服务是否在跑、网络是否同网段可达。
- 卡在 2/3 步：检查脚本里 `FILE_SERVER_IP` 是否为 `192.168.253.251`
  （即 option66 字段有没有填对），以及文件是否真的在 `configuration/` / `version/` 子目录。

---

## 六、排错速查

| 现象 | 原因 | 处理 |
|------|------|------|
| ZTP 启动即失败，找不到 bootfile | `bootfile-name` 写成 `ztp_script.py` | 改为 `scripts/ztp_script.py` |
| 设备拉 bootfile 超时 | 跨网段路由不通 / TFTP 服务未起 | 见第三节；确认 PC TFTP 在跑、同网段可达 |
| 拉到脚本后卡在 configuration/version 404 | 脚本 `FILE_SERVER_IP` 不是 PC IP（option66 留空） | 工具 option66 显式填 `192.168.253.251` 后重新生成脚本 |
| 设备拿到地址但不回 REQUEST | 同网段有别的 DHCP 服务器竞争 | 关掉其他 DHCP（本方案用交换机，关工具内置 DHCP） |
| 文件下载“成功”但 flash 无文件 | `FILE_SERVER_IP` 与实际 TFTP 服务器不一致（假成功） | 确认 option66 = PC 实际 IP，两层 IP 一致 |
