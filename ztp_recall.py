# -*- coding: utf-8 -*-
"""配置回采对比模块（ZTP 下发后核对设备实际运行配置）

设计原则：
  - 纯函数 + 一个基于 paramiko 的 SSH CLI 回采器，不依赖主程序内部状态，可独立测试。
  - 复用 paramiko（netconf_client 已带，无需新增第三方依赖）。
  - 回采命令完全可自定义：用户可指定任意 CLI 命令（如 dis cur / dis version /
    dis dev man / dis ll ne l 等），最后自动追加结束符（默认 #9999）作为会话终止标记，
    读至结束符即停，避免依赖脆弱的空闲超时 / 提示符正则。
  - 比对逻辑依据知识库「配置比对方法论与规则集」：
      · sysname 配对（不信任文件名，先确认设备身份）
      · 剥离会话噪声（注释/提示符/分页/回显命令）
      · 行级归一化后做差集
      · 白名单区分「干扰项(默认配置)」与「真差异(漏刷/多余)」
"""

import os
import re
import time

try:
    import paramiko
    HAS_PARAMIKO = True
except Exception:
    HAS_PARAMIKO = False


# ----------------------------------------------------------------- 会话噪声（两侧都剔除）
# 这些行来自 CLI 会话本身或纯注释，与"配置是否刷成功"无关，比对时直接丢弃。
SESSION_NOISE = [
    re.compile(r'^\s*#'),
    re.compile(r'^\s*!'),
    re.compile(r'^\s*//'),
    re.compile(r'^\s*$'),
    re.compile(r'^\s*<[^>]*>\s*$'),                 # 提示符 <sysname>
    re.compile(r'----\s*more\s*----', re.I),        # 分页符
    re.compile(r'^\s*display\s+current-configuration', re.I),
    re.compile(r'^\s*screen-length\s+disable', re.I),
    re.compile(r'^\s*undo\s+terminal\s+monitor', re.I),
    re.compile(r'^\s*system-view\s*$', re.I),
    re.compile(r'^\s*return\s*$', re.I),
    re.compile(r'^\s*header\s+', re.I),             # 登录 banner 多为默认
    re.compile(r'^\s*save\s', re.I),                # 回显 save 命令
]

# ----------------------------------------------------------------- 干扰项（仅运行侧作为"可忽略"标记）
# 这些行即便出现在运行配置、又不在下发件里，也通常是设备出厂/系统默认，非本次业务下发。
# 仅用于把"多余"清单分级为「干扰项(可忽略)」与「多余配置(需确认)」，不影响漏配判定。
DEFAULT_RUNNING_ONLY = [
    re.compile(r'^\s*clock\s+', re.I),
    re.compile(r'^\s*stp\s+', re.I),
    re.compile(r'^\s*info-center\s+', re.I),
    re.compile(r'^\s*snmp-agent\s+', re.I),
    re.compile(r'^\s*local-user\s+', re.I),
    re.compile(r'^\s*user-interface\s+', re.I),
    re.compile(r'^\s*password-control\s+', re.I),
    re.compile(r'^\s*protocol\s+', re.I),
    re.compile(r'^\s*undo\s+ip\s+https\s+enable', re.I),
    re.compile(r'^\s*ssh\s+', re.I),
    re.compile(r'^\s*ntp-service\s+', re.I),
    re.compile(r'^\s*domain\s+', re.I),
    # Comware 7 运行配置里常见、但 ZTP 下发件通常不带的出厂/系统默认行：
    # 终端线（line 写法，与 user-interface 互补，Comware 7 常用 line vty/aux/class）
    re.compile(r'^\s*line\s+(vty|aux|class)\b', re.I),
    re.compile(r'^\s*telnet\s+server\b', re.I),
    re.compile(r'^\s*undo\s+telnet\s+server\b', re.I),
    re.compile(r'^\s*lldp\s+global\s+enable\b', re.I),
    re.compile(r'^\s*ftp\s+server\b', re.I),
    re.compile(r'^\s*undo\s+ftp\s+server\b', re.I),
    re.compile(r'^\s*public-key\b', re.I),
    re.compile(r'^\s*pki\b', re.I),
    # 终端线块内的默认子命令（与 line 块配套，避免父行是干扰项、子命令却变"真多余"的割裂）
    re.compile(r'^\s*authentication-mode\b', re.I),
    re.compile(r'^\s*user-role\b', re.I),
]

# 提示符正则：<sysname> 或 [sysname]，用于从回显行里剥离前缀拿到真实命令
_PROMPT_RE = re.compile(r'^[^\S\n]*[<\[][^>\]]*[>\]]')


def _normalize_line(line):
    """折叠空白 + 转小写（H3C 命令行大小写不敏感）。"""
    s = line.strip().rstrip('\r')
    s = re.sub(r'\s+', ' ', s)
    return s.lower()


def _is_session_noise(line):
    s = line.strip()
    for pat in SESSION_NOISE:
        if pat.search(s):
            return True
    return False


def _is_default_running_only(line):
    s = line.strip()
    for pat in DEFAULT_RUNNING_ONLY:
        if pat.search(s):
            return True
    return False


def normalize_config_text(text):
    """返回规范化后的命令列表（去会话噪声、归一、去重保序）。"""
    out = []
    seen = set()
    for raw in (text or '').splitlines():
        if _is_session_noise(raw):
            continue
        norm = _normalize_line(raw)
        if not norm:
            continue
        if norm in seen:
            continue
        seen.add(norm)
        out.append(norm)
    return out


def extract_sysname(text):
    """从配置文本提取 sysname（用于设备身份配对）。"""
    for line in (text or '').splitlines():
        m = re.match(r'\s*sysname\s+(\S+)', line, re.I)
        if m:
            return m.group(1)
    return None


# ----------------------------------------------------------------- 下发配置访问信息提取（供回采自动填充 IP/账号密码）
_INTERFACE_RE = re.compile(r'^\s*interface\s+(\S+(?:\s\S+)?)\s*$')
_UNDO_INTERFACE_RE = re.compile(r'^\s*undo\s+interface\b')
_IPADDR_RE = re.compile(
    r'^\s*ip\s+address\s+(\d{1,3}(?:\.\d{1,3}){3})\s+'
    r'(\d{1,3}(?:\.\d{1,3}){3}|\d{1,2})\s*$')
_LOCALUSER_RE = re.compile(r'^\s*local-user\s+(\S+)(?:\s+class\s+\S+)?')
_PASSWORD_RE = re.compile(r'^\s*password\s+(simple|cipher)\s+(\S+)')
_SETAUTH_RE = re.compile(r'^\s*set\s+authentication\s+password\s+(simple|cipher)\s+(\S+)')
_VTY_RE = re.compile(r'^\s*line\s+vty\b')
_AUTHMODE_RE = re.compile(r'^\s*authentication-mode\s+(scheme|password|none)')


def extract_config_access(text):
    """从下发 .cfg 文本提取管理访问信息（纯解析，无网络/无 Tk 依赖）。

    返回 dict:
      sysname:        str|None
      ip_candidates:  list of (interface, ip, mask)  —— 所有三层口带静态 IP 的接口
      accounts:       list of {user, pwd, cipher(bool), source}
      vty_mode:      'scheme'|'password'|'none'|None
      console_pwd:    {pwd, cipher}|None
    说明：local-user 与 password 可能跨行（H3C 常见写法），用状态机配对；
      password cipher（密文）时 pwd=None，需手动填写。
    """
    result = {
        'sysname': None,
        'ip_candidates': [],
        'accounts': [],
        'vty_mode': None,
        'console_pwd': None,
    }
    cur_iface = None
    cur_user = None
    in_vty = False
    for raw in (text or '').splitlines():
        line = raw.rstrip('\n')
        if result['sysname'] is None:
            m = re.match(r'\s*sysname\s+(\S+)', line, re.I)
            if m:
                result['sysname'] = m.group(1)
                continue
        if _UNDO_INTERFACE_RE.match(line):
            cur_iface = None
            continue
        m = _INTERFACE_RE.match(line)
        if m:
            cur_iface = m.group(1)
            continue
        if cur_iface is not None:
            m = _IPADDR_RE.match(line)
            if m:
                result['ip_candidates'].append((cur_iface, m.group(1), m.group(2)))
                continue
        m = _LOCALUSER_RE.match(line)
        if m:
            cur_user = m.group(1)
            mp = _PASSWORD_RE.search(line)  # 单行写法 local-user x password simple y
            if mp:
                result['accounts'].append({
                    'user': cur_user,
                    'pwd': mp.group(2) if mp.group(1) == 'simple' else None,
                    'cipher': mp.group(1) == 'cipher',
                    'source': 'local-user',
                })
                cur_user = None
            continue
        if cur_user is not None:
            m = _PASSWORD_RE.match(line)
            if m:
                result['accounts'].append({
                    'user': cur_user,
                    'pwd': m.group(2) if m.group(1) == 'simple' else None,
                    'cipher': m.group(1) == 'cipher',
                    'source': 'local-user',
                })
                cur_user = None
                continue
        if _VTY_RE.match(line):
            in_vty = True
            continue
        if in_vty:
            m = _AUTHMODE_RE.match(line)
            if m:
                result['vty_mode'] = m.group(1)
                in_vty = False
            elif line.strip().startswith('#') or _INTERFACE_RE.match(line) or _LOCALUSER_RE.match(line):
                in_vty = False
        m = _SETAUTH_RE.match(line)
        if m:
            result['console_pwd'] = {
                'pwd': m.group(2) if m.group(1) == 'simple' else None,
                'cipher': m.group(1) == 'cipher',
            }
            continue
    return result


def load_issued_config(path):
    """读取下发配置文件内容；不存在返回空串。"""
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()
    except Exception:
        return ''


# ----------------------------------------------------------------- 回采输出拆分
def _cmd_match(cmd, label):
    """命令回显匹配（宽松）：处理设备可能回显缩写或展开形式。"""
    a, b = cmd.strip().lower(), label.strip().lower()
    if not a or not b:
        return False
    return a == b or a.startswith(b) or b.startswith(a)


def split_command_outputs(raw, commands, terminator='#9999', ignore_labels=None):
    """把一次会话的原始回传文本，按命令回显边界拆成 {命令: 该命令输出}。

    采用「提示符边界」切分，与设备回显的是缩写还是展开写法无关：
      · 以提示符（<SW-A> / [SW-A]）开头的行即命令回显边界；
      · 相邻两个边界之间的文本，就是中间那条命令的输出；
      · 结束符 #9999 行本身是最后一个边界，其输出（通常是报错）被丢弃；
      · ignore_labels 中的内部命令（如 screen-length disable / undo terminal
        monitor）虽也会被设备回显成边界，但不属于用户采集命令，直接跳过；
      · 边界 label 优先归并到用户的原始命令（宽松匹配），否则保留设备回显原文。
    返回 dict：命令 -> 该命令的输出文本（已去回显行）。
    """
    ignore = set(x.strip().lower() for x in (ignore_labels or []))
    lines = (raw or '').splitlines()
    # 1) 找所有边界行：以提示符开头且后面有内容（跳过内部命令）
    bounds = []  # (行索引, 提示符后内容)
    for idx, line in enumerate(lines):
        m = _PROMPT_RE.match(line)
        if m:
            label = line[m.end():].strip()
            if label and label.lower() not in ignore:
                bounds.append((idx, label))
    if not bounds:
        # 退化：没有任何命令回显（极少见），把整段兜底为首个命令的输出
        if commands:
            return {commands[0]: (raw or '').strip()}
        return {}
    # 2) 按相邻边界切分输出块
    blocks = {}
    order = []
    for i, (idx, label) in enumerate(bounds):
        if label == terminator:
            continue  # 结束符块（报错信息）丢弃
        start = idx + 1
        end = bounds[i + 1][0] if i + 1 < len(bounds) else len(lines)
        text = '\n'.join(lines[start:end]).strip()
        if label not in blocks:
            blocks[label] = text
        order.append(label)
    # 3) 把边界 label 归并到用户命令（宽松匹配），其余保留设备回显原文
    per_cmd = {}
    for label in order:
        if label in per_cmd:
            continue
        key = label
        for c in commands:
            if _cmd_match(c, label):
                key = c
                break
        per_cmd[key] = blocks[label]
    return per_cmd


# 配置行特征：运行配置块会密集出现这些关键字，用于内容打分判定
_CONFIG_HINTS = [
    re.compile(r'^\s*sysname\s', re.I),
    re.compile(r'^\s*interface\s', re.I),
    re.compile(r'^\s*vlan\s', re.I),
    re.compile(r'^\s*ip\s', re.I),
    re.compile(r'^\s*route\s', re.I),
    re.compile(r'^\s*(?:ospf|bgp|isis|rip)\b', re.I),
    re.compile(r'^\s*acl\s', re.I),
    re.compile(r'^\s*local-user\s', re.I),
    re.compile(r'^\s*port\s+link-mode\s', re.I),
    re.compile(r'^\s*loopback\s', re.I),
    re.compile(r'^\s*description\s', re.I),
    re.compile(r'^\s*stp\s', re.I),
    re.compile(r'^\s*mpls\s', re.I),
    re.compile(r'^\s*ntp\s', re.I),
    re.compile(r'^\s*snmp\s', re.I),
    re.compile(r'^\s*radius\s', re.I),
    re.compile(r'^\s*domain\s', re.I),
    re.compile(r'^\s*mac-address\s', re.I),
    re.compile(r'^\s*user-interface\s', re.I),
]


def _config_score(text):
    """粗略评估一段文本"像不像运行配置"，返回命中特征行数。"""
    score = 0
    for line in (text or '').splitlines():
        for pat in _CONFIG_HINTS:
            if pat.search(line):
                score += 1
                break
    return score


def find_config_block(per_cmd):
    """从回采结果中挑出运行配置块（用于比对 issued vs running）。

    判定顺序（与命令名 / 设备回显写法无关，都能正确命中）：
      1) 优先 label 命中 dis cur / display current-configuration；
      2) 否则按"内容像不像配置"打分，取得分最高的块
         （运行配置必含 sysname/interface/vlan/ip 等密集配置行）；
      3) 都为空再兜底首个非空块。
    """
    # 1) label 精确偏好（缩写 / 展开写法都覆盖）
    for cmd, text in per_cmd.items():
        if text.strip() and (re.search(r'display\s+current-configuration', cmd, re.I)
                             or re.search(r'(?:\bdis\b|\bdisplay\b)\s+cur', cmd, re.I)):
            return text
    # 2) 内容打分：取最像配置的那块（抗"用户自定义命令名 / 设备展开回显"）
    best, best_score = '', -1
    for text in per_cmd.values():
        if not text.strip():
            continue
        s = _config_score(text)
        if s > best_score:
            best, best_score = text, s
    if best_score > 0:
        return best
    # 3) 兜底：首个非空块
    for text in per_cmd.values():
        if text.strip():
            return text
    return ''


# ----------------------------------------------------------------- 比对核心
def compare_configs(issued_text, running_text, expected_sysname=None):
    """核心比对：下发件 vs 回采 dis cur。

    返回结构化结果：
      identity_ok / running_sysname          —— 设备身份配对
      missing                                —— 下发但运行中没有 = 漏刷候选(真差异)
      extra_interference / extra_real        —— 运行中有但下发没有，分级为干扰项/真多余
      matched_count                          —— 命中条数
      issued_count / running_count           —— 归一后两侧条数
    """
    issued = normalize_config_text(issued_text)
    running = normalize_config_text(running_text)
    issued_set = set(issued)
    running_set = set(running)

    missing = sorted(issued_set - running_set)
    running_only = sorted(running_set - issued_set)

    extra_interference = [x for x in running_only if _is_default_running_only(x)]
    extra_real = [x for x in running_only if not _is_default_running_only(x)]

    running_sysname = extract_sysname(running_text)
    identity_ok = None
    if expected_sysname and running_sysname:
        identity_ok = (expected_sysname.lower() == running_sysname.lower())

    return {
        'issued_count': len(issued),
        'running_count': len(running),
        'matched_count': len(issued_set & running_set),
        'missing': missing,
        'extra_interference': extra_interference,
        'extra_real': extra_real,
        'running_sysname': running_sysname,
        'identity_ok': identity_ok,
        'expected_sysname': expected_sysname,
    }


# ----------------------------------------------------------------- SSH 回采器
def ssh_recall_commands(host, username, password, commands, port=22,
                        connect_timeout=15, read_timeout=8, total_timeout=120,
                        terminator='#9999'):
    """SSH（CLI）回采：依次执行 commands，最后发送 terminator 作为结束符，读至结束符即停。

    参数：
      host/username/password/port  SSH 连接信息
      commands                    命令列表（每行一条，无需包含结束符）
      terminator                  结束符，发送它用于标记会话结束；读缓冲出现即停止读取
    返回：
      (per_cmd, raw, error_or_None, truncated)
        per_cmd    -> {命令: 该命令输出文本}
        raw        -> 原始回传全文
        error      -> 出错信息字符串，成功为 None
        truncated  -> 是否可能不完整：循环因超过 total_timeout / 对端关闭而停止，
                      而非读到结束符 #9999。此时 raw 仅为部分数据，比对结果仅供参考。
    """
    if not HAS_PARAMIKO:
        return {}, '', '未安装 paramiko，无法 SSH 回采（请 pip install paramiko）', False
    if not commands:
        return {}, '', '回采命令列表为空', False
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(host, port=int(port), username=username, password=password,
                       timeout=connect_timeout, allow_agent=False, look_for_keys=False)
        try:
            chan = client.invoke_shell()
            chan.settimeout(read_timeout)
            buf = b''
            # H3C V7 兼容：invoke_shell 后先等 2s 让设备 shell 启动并吐初始 banner
            # （实测 WX2580H/ S5130S 等设备 shell 启动有 0.3~1.5s 延迟，立即发命令会被吞）
            try:
                _init_deadline = time.time() + 2.0
                while time.time() < _init_deadline:
                    try:
                        _d = chan.recv(4096)
                    except Exception:
                        break  # 空闲超时（已读不到更多数据），shell 就绪可继续
                    if not _d:
                        break
                    buf += _d
                    # 看到提示符（<...> 或 <...> 形式）就停止等待
                    if b'>' in _d or b']' in _d:
                        break
            except Exception:
                pass
            try:
                # 先关闭分屏与终端监控，避免分页截断 / 告警刷屏干扰回采
                chan.sendall(b'screen-length disable\n')
                time.sleep(0.4)
                chan.sendall(b'undo terminal monitor\n')
                time.sleep(0.4)
                # 逐条发送用户命令
                for cmd in commands:
                    chan.sendall((cmd + '\n').encode('utf-8', 'replace'))
                    time.sleep(0.4)
                # 发送结束符：作为读取终止标记，避免依赖空闲超时 / 提示符正则
                chan.sendall((terminator + '\n').encode('utf-8', 'replace'))
                # 读取直到结束符 #9999 出现为止。
                # 设计要点：#9999 才是真正的"会话结束"信号；recv 空闲超时只说明设备
                # 暂时没发数据——可能是慢设备 / 大配置正在生成，不能据此截断返回，
                # 否则真实设备会拿到不完整的回采结果，造成误报"漏刷"。
                # 仅当已见结束符或超过总时限 total_timeout 才停止读取。
                term_b = terminator.encode('utf-8', 'replace')
                deadline = time.time() + total_timeout
                while True:
                    try:
                        data = chan.recv(4096)
                    except Exception:
                        # 空闲超时：已见结束符 -> 正常收尾；超总时限 -> 兜底停止；
                        # 否则视为慢设备，继续等待后续数据（绝不提前截断）
                        if term_b in buf or time.time() > deadline:
                            break
                        continue
                    if not data:
                        break
                    buf += data
                    if term_b in buf:
                        break
            except Exception:
                pass
            raw = buf.decode('utf-8', errors='replace')
            truncated = term_b not in buf  # 因超时/对端关闭而非结束符停止 -> 可能不完整
            if not raw.strip():
                return {}, '', '回采为空：设备无返回（可能原因：1)账号权限不足被踢回 0 级视图；2)dis cur 等命令不存在或被禁用；3)设备刚启动 shell 未就绪）', truncated
            per_cmd = split_command_outputs(
                raw, commands, terminator,
                ignore_labels=['screen-length disable', 'undo terminal monitor'])
            return per_cmd, raw, None, truncated
        finally:
            try:
                client.close()
            except Exception:
                pass
    except paramiko.AuthenticationException as e:
        return {}, '', '认证失败: {}（请确认 SSH 凭据区用户名/密码，或该账号是否允许 SSH 登录）'.format(e), False
    except paramiko.NoValidConnectionsError as e:
        return {}, '', '连接失败: {}（请确认管理IP/端口22 可达，且设备已开启 SSH 服务）'.format(e), False
    except Exception as e:
        # 常见异常分类：超时 / 拒绝 / 网络不可达
        msg = str(e)
        low = msg.lower()
        if 'timed out' in low or 'timeout' in low:
            hint = '（管理IP不通 / SSH 端口未开 / 防火墙拦截）'
        elif 'refused' in low:
            hint = '（设备 SSH 端口未开，或未开启 STelnet 服务）'
        elif 'no route' in low or 'unreachable' in low:
            hint = '（管理IP不可达 / 路由不通）'
        elif 'dns' in low or 'getaddrinfo' in low:
            hint = '（管理IP是域名？当前不支持域名，请填 IP）'
        else:
            hint = ''
        return {}, '', 'SSH 连接异常: {} {}'.format(e, hint).strip(), False


# 简单明文口令关键字（仅认 simple/plain；hash/cipher 不可逆，不参与提取）
_PLAIN_PWD_KIND = ('simple', 'plain')
_RE_USER_HEAD = re.compile(
    r'^\s*local-user\s+(\S+)(?:\s+class\s+(\S+))?\s*$')
_RE_PWD_LINE = re.compile(
    r'^\s*password\s+(simple|plain|hash|cipher)\s+(\S+)\s*$')
_RE_SVC_TYPE = re.compile(r'^\s*service-type\s+(.+)$')
_RE_USER_ROLE = re.compile(r'^\s*authorization-attribute\s+user-role\s+(\S+)')
_RE_USER_LEVEL = re.compile(r'^\s*authorization-attribute\s+level\s+(\d+)')
_RE_ADMIN_ROLE = re.compile(
    r'^\s*(authorization-attribute\s+user-role\s+network-admin|'
    r'authorization-attribute\s+level\s+(?:3|15)|'
    r'local-user\s+\S+\s+class\s+manage)\s*$', re.IGNORECASE)


def extract_ssh_creds_from_cfg(cfg_path):
    """从下发配置文件里正则提取可 SSH 登录的明文账号密码。

    设计要点：
      · 按 local-user 块切分（下一个 local-user / 文件末结束）；块内扫描 password 行
      · 仅认 simple / plain 关键字；hash / cipher 不可逆直接跳过
      · 多用户时按"管理角色 + SSH 服务类型"打分选优：
          network-admin / level 3 / level 15 / class manage +30
          service-type 含 ssh +20
        同分取块顺序靠前的；都没匹配取第一个有明文密码的
      · 匹配宽松：class 关键字大小写都认、user-role 后跟角色名、level 数字直接抓
      · 返回 (user, password) 或 (None, None)
    """
    try:
        text = open(cfg_path, encoding='utf-8', errors='replace').read()
    except Exception:
        return None, None
    lines = text.splitlines()
    blocks = []   # 每个元素是 (user_name, [lines])
    cur_user = None
    cur_lines = []
    for line in lines:
        m = _RE_USER_HEAD.match(line)
        if m:
            if cur_user is not None:
                blocks.append((cur_user, cur_lines))
            cur_user = m.group(1)
            cur_lines = [line]
            continue
        if cur_user is not None:
            cur_lines.append(line)
            if line.strip().startswith('#') and not cur_lines[:-1]:
                # 注释开头视为下一块前奏；不立即结束，避免误切
                pass
    if cur_user is not None:
        blocks.append((cur_user, cur_lines))

    best = None   # (score, order, user, pwd)
    for order, (user, body) in enumerate(blocks):
        pwd = None
        score = 0
        for bl in body:
            mp = _RE_PWD_LINE.match(bl)
            if mp:
                kind = mp.group(1).lower()
                if kind in _PLAIN_PWD_KIND:
                    pwd = mp.group(2)
                else:
                    pwd = None   # hash/cipher 直接清空，跳过该用户
                    break
                continue
            if _RE_ADMIN_ROLE.match(bl):
                score += 30
                continue
            ms = _RE_SVC_TYPE.match(bl)
            if ms and 'ssh' in ms.group(1).lower():
                score += 20
                continue
        if pwd is None:
            continue
        cand = (score, -order, user, pwd)   # 同分取块顺序靠前（order 小）
        if best is None or cand > best:
            best = cand
    if best is None:
        return None, None
    return best[2], best[3]


if __name__ == '__main__':
    # 自检①：比对逻辑不依赖网络，可离线验证
    issued = "sysname SW-A\ninterface GigabitEthernet1/0/1\n port link-mode bridge\n"
    running = "sysname SW-A\ninterface GigabitEthernet1/0/1\n port link-mode bridge\n vlan 10\n"
    r = compare_configs(issued, running, expected_sysname='SW-A')
    assert r['identity_ok'] is True and r['missing'] == [] and r['extra_real'] == ['vlan 10'], r
    print("比对自检 OK:", r['identity_ok'], r['missing'], r['extra_real'], r['extra_interference'])

    # 自检②：输出拆分与结束符截断（模拟设备回显）
    fake_raw = (
        "<SW-A>screen-length disable\n"
        "<SW-A>undo terminal monitor\n"
        "<SW-A>dis cur\n"
        "sysname SW-A\n"
        "interface GigabitEthernet1/0/1\n"
        " port link-mode bridge\n"
        "<SW-A>dis version\n"
        "H3C Comware 7\n"
        "<SW-A>#9999\n"
        "             ^\n"
        "% Unrecognized command found at '^' position.\n"
    )
    cmds = ["dis cur", "dis version"]
    per = split_command_outputs(fake_raw, cmds, '#9999')
    assert 'dis cur' in per and 'dis version' in per, per
    assert '#9999' not in per['dis version'], per
    assert 'sysname SW-A' in per['dis cur'], per
    assert 'H3C Comware 7' in per['dis version'], per
    cfg = find_config_block(per)
    assert 'sysname SW-A' in cfg, cfg
    print("拆分自检 OK: dis cur 块行数=", len(per['dis cur'].splitlines()),
          ", dis version 块行数=", len(per['dis version'].splitlines()))

    # 自检③：设备展开回显（缩写命令被回显为完整写法）仍能正确拆分与取配置
    fake_raw_exp = (
        "<SW-A>screen-length disable\n"
        "<SW-A>undo terminal monitor\n"
        "<SW-A>display current-configuration\n"
        "sysname SW-A\n"
        "interface GigabitEthernet1/0/1\n"
        " port link-mode bridge\n"
        "<SW-A>display version\n"
        "H3C Comware 7\n"
        "<SW-A>#9999\n"
        "             ^\n"
        "% Unrecognized command found at '^' position.\n"
    )
    cmds_exp = ["dis cur", "dis version"]
    per_exp = split_command_outputs(fake_raw_exp, cmds_exp, '#9999')
    # 边界切分不依赖"回显==输入"，展开回显的命令块仍被完整捕获
    assert 'display current-configuration' in per_exp, per_exp
    assert 'sysname SW-A' in per_exp['display current-configuration'], per_exp
    # find_config_block 用 label 正则同时覆盖 dis cur 与 display current-configuration
    cfg_exp = find_config_block(per_exp)
    assert 'sysname SW-A' in cfg_exp and 'port link-mode bridge' in cfg_exp, cfg_exp
    print("展开回显自检 OK: per_cmd keys=", list(per_exp.keys()),
          ", 配置块命中=", 'sysname SW-A' in cfg_exp)

    # 自检④：内部 setup 命令回显应被 ignore_labels 过滤，不污染用户命令展示
    per_flt = split_command_outputs(
        fake_raw_exp, cmds_exp, '#9999',
        ignore_labels=['screen-length disable', 'undo terminal monitor'])
    assert 'screen-length disable' not in per_flt, per_flt
    assert 'undo terminal monitor' not in per_flt, per_flt
    assert 'display current-configuration' in per_flt, per_flt
    assert 'sysname SW-A' in find_config_block(per_flt), per_flt
    print("忽略内部命令自检 OK: 过滤后 keys=", list(per_flt.keys()))

    # 自检⑤：用户自定义命令名（label 不含 cur/current-configuration）也能靠内容识别配置块
    fake_custom = (
        "<SW-A>scr dis\n"
        "sysname SW-A\n"
        "interface GigabitEthernet1/0/1\n"
        " port link-mode bridge\n"
        "vlan 10\n"
        "<SW-A>dis version\n"
        "H3C Comware 7\n"
        "<SW-A>#9999\n"
        "% Unrecognized command found at '^' position.\n"
    )
    cmds_c = ["scr dis", "dis version"]
    per_c = split_command_outputs(fake_custom, cmds_c, '#9999')
    cfg_c = find_config_block(per_c)
    assert 'sysname SW-A' in cfg_c and 'port link-mode bridge' in cfg_c, cfg_c
    # 必须选到 scr dis 块而非 dis version 块
    assert 'H3C Comware 7' not in cfg_c, cfg_c
    print("内容识别配置块自检 OK: 命中配置块含 sysname=", 'sysname SW-A' in cfg_c)

    # 自检⑥：慢设备（前几次 recv 超时未返回任何数据）不应被提前截断
    import types as _types
    _fake_pk = _types.SimpleNamespace()
    class _SlowChan:
        def __init__(self, script, timeouts_before=2):
            self.script = script; self.tb = timeouts_before; self.done = False
        def settimeout(self, t): pass
        def sendall(self, d): pass
        def recv(self, n):
            if self.tb > 0:
                self.tb -= 1
                raise TimeoutError("simulated slow idle")
            if not self.done:
                self.done = True
                return self.script.encode('utf-8', 'replace')
            raise TimeoutError("idle after data")
    class _SlowClient:
        def __init__(self): self.chan = None
        def set_missing_host_key_policy(self, p): pass
        def connect(self, *a, **k): pass
        def invoke_shell(self):
            self.chan = _SlowChan(script_slow, timeouts_before=2); return self.chan
        def close(self): pass
    _fake_pk.SSHClient = _SlowClient
    _fake_pk.AutoAddPolicy = object
    script_slow = (
        "<SW-A>screen-length disable\n"
        "<SW-A>undo terminal monitor\n"
        "<SW-A>dis cur\n"
        "sysname SW-A\n"
        "interface GigabitEthernet1/0/1\n"
        " port link-mode bridge\n"
        "<SW-A>dis version\n"
        "H3C Comware 7\n"
        "<SW-A>#9999\n"
        "% Unrecognized command found at '^' position.\n"
    )
    _orig_pk = paramiko
    paramiko = _fake_pk  # 替换为假 paramiko，模拟慢设备
    per_slow, raw_slow, err_slow, truncated_slow = ssh_recall_commands("h", "u", "p", ["dis cur", "dis version"], port=22)
    paramiko = _orig_pk  # 还原，避免影响其它测试
    assert err_slow is None, err_slow
    assert truncated_slow is False, "慢设备正常结束不应标记 truncated"
    assert 'sysname SW-A' in per_slow.get('dis cur', ''), per_slow
    # 关键：前两次 recv 超时未截断，整段仍被完整捕获
    assert 'port link-mode bridge' in per_slow['dis cur'], per_slow
    assert '#9999' not in per_slow.get('dis version', ''), per_slow
    print("慢设备超时自检 OK: 未截断, dis cur 含端口=", 'port link-mode bridge' in per_slow['dis cur'])

    # 自检⑦：设备未在超时内给出结束符 #9999（卡住/部分返回）应标记 truncated=True
    class _PartialChan:
        def __init__(self, partial):
            self.partial = partial; self.sent = False
        def settimeout(self, t): pass
        def sendall(self, d): pass
        def recv(self, n):
            if not self.sent:
                self.sent = True
                return self.partial.encode('utf-8', 'replace')  # 只回部分数据且无 #9999
            raise TimeoutError("idle forever")
    class _PartialClient:
        def __init__(self): self.chan = None
        def set_missing_host_key_policy(self, p): pass
        def connect(self, *a, **k): pass
        def invoke_shell(self):
            self.chan = _PartialChan("sysname SW-A\ninterface GigabitEthernet1/0/1\n")
            return self.chan
        def close(self): pass
    _fake_pk2 = _types.SimpleNamespace()
    _fake_pk2.SSHClient = _PartialClient
    _fake_pk2.AutoAddPolicy = object
    _orig_pk2 = paramiko
    paramiko = _fake_pk2
    # total_timeout=1 加速测试：1s 内未收到 #9999 即停，应标记 truncated
    _, _, err_p, truncated_p = ssh_recall_commands(
        "h", "u", "p", ["dis cur"], port=22, total_timeout=1)
    paramiko = _orig_pk2
    assert err_p is None, err_p
    assert truncated_p is True, "超时未收到结束符必须标记 truncated"
    print("截断标记自检 OK: truncated=", truncated_p)

    # 自检⑧：下发配置访问信息提取（sysname / 多 IP 候选 / local-user 跨行密码 / cipher / vty 模式）
    cfg_sample = """
sysname SW-TEST-01
#
interface M-GigabitEthernet0/0/0
 ip address 12.255.177.145 255.255.255.0
#
undo interface Vlan-interface1
#
interface Vlan-interface401
 ip address 21.240.107.129 255.255.255.192
#
interface LoopBack1
 ip address 11.247.8.77 255.255.255.255
#
# —— H3C V7 风格的 CIDR 数字掩码写法（v9.7 新增兼容）——
interface Vlan-interface 1
 ip address 192.168.253.2 24
#
interface GigabitEthernet1/0/1
 ip address 10.0.0.1 30
#
line vty 0 63
 authentication-mode scheme
#
local-user NMSUser class manage
 password simple NmsEag@2017
 service-type ssh terminal
#
local-user admin class manage
 password cipher $c$abc123def456
 service-type ssh terminal
#
set authentication password simple ConsolePwd
"""
    info = extract_config_access(cfg_sample)
    assert info['sysname'] == 'SW-TEST-01', info
    ifaces = [c[0] for c in info['ip_candidates']]
    assert 'M-GigabitEthernet0/0/0' in ifaces, ifaces
    assert 'Vlan-interface401' in ifaces, ifaces
    assert 'LoopBack1' in ifaces, ifaces
    assert 'Vlan-interface1' not in ifaces, "undo interface 不应被算作候选"
    # v9.7 新增：CIDR 数字掩码写法必须识别（点分 + 数字两种都收）
    # 同时兼容带空格的接口名（如 H3C V7 的 "interface vlan 1"）
    assert 'Vlan-interface 1' in ifaces, "CIDR 写法的 Vlan-interface 1 未识别: {}".format(ifaces)
    assert 'GigabitEthernet1/0/1' in ifaces, "CIDR 写法的 GigabitEthernet1/0/1 未识别: {}".format(ifaces)
    # CIDR 写法的 IP 与掩码也要正确解析
    cidr_entries = {c[0]: (c[1], c[2]) for c in info['ip_candidates']}
    assert cidr_entries.get('Vlan-interface 1') == ('192.168.253.2', '24'), cidr_entries
    assert cidr_entries.get('GigabitEthernet1/0/1') == ('10.0.0.1', '30'), cidr_entries
    # 两个 local-user：NMSUser 明文、admin cipher
    users = {a['user']: a for a in info['accounts']}
    assert 'NMSUser' in users and users['NMSUser']['pwd'] == 'NmsEag@2017' and users['NMSUser']['cipher'] is False, users
    assert 'admin' in users and users['admin']['pwd'] is None and users['admin']['cipher'] is True, users
    assert info['vty_mode'] == 'scheme', info
    assert info['console_pwd'] == {'pwd': 'ConsolePwd', 'cipher': False}, info
    print("配置访问信息提取自检 OK: sysname=", info['sysname'],
          ", IP候选数=", len(info['ip_candidates']),
          ", 账号=", [(a['user'], a['cipher']) for a in info['accounts']])
