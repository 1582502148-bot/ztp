# -*- coding: utf-8 -*-
"""配置回采管理（v2）：recall_config.json 读写 + 并发 SSH 回采 + 比对 + 存档。

复用 ztp_recall 的全部纯函数（ssh_recall_commands / compare_configs /
find_config_block / extract_ssh_creds_from_cfg），不重复造轮子。

安全约束
--------
  · 密码只用于 SSH 连接，任何 view/diff 接口都不回传（has_pwd 布尔代替）；
  · 更新凭据时 pwd 传空表示「保留旧密码」，不会被覆盖成空；
  · 回采在后台线程池执行（paramiko 阻塞 IO），进度经 bus 推 WS，不卡事件循环。
"""

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from bus import bus
import ztp_recall

DEFAULT_COMMANDS = ['dis cur', 'dis version', 'dis dev man', 'dis ll ne l']

# 管理 IP 的「优先接口」（全局设置，存 recall_config.json）。
# auto = 按 v1 默认倾向：管理口 > Vlan-interface1 > loopback > 其他 Vlan-interface > 其他三层口；
# 其余取值表示「先试这一类，配置里没有这一类再回退到 auto 顺序」。
IP_PREFER_MODES = ('auto', 'mgt', 'vlan1', 'loopback', 'vlan')
IP_PREFER_TIER = {'mgt': 0, 'vlan1': 1, 'loopback': 2, 'vlan': 3}


class RecallManager(object):
    def __init__(self, state):
        self.state = state
        self._lock = threading.RLock()
        self.results = {}
        self.running = False
        self.stop_flag = False
        self._worker = None

    @property
    def path(self):
        return os.path.join(self.state.tftp_root, 'recall_config.json')

    @property
    def out_dir(self):
        return os.path.join(self.state.tftp_root, 'recall_outputs')

    # ------------------------------------------------------------------ 配置
    def load(self):
        cfg = {'ips': {}, 'commands': list(DEFAULT_COMMANDS), 'total_timeout': 120,
               'read_timeout': 8, 'concurrency': 10, 'creds': {}, 'ip_prefer': 'auto'}
        try:
            if os.path.isfile(self.path):
                with open(self.path, 'r', encoding='utf-8') as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    cfg['ips'] = d.get('ips') or {}
                    cmds = [c for c in (d.get('commands') or [])
                            if isinstance(c, str) and c.strip() and c.strip() != 'scr dis']
                    cfg['commands'] = cmds or list(DEFAULT_COMMANDS)
                    cfg['total_timeout'] = int(d.get('total_timeout') or 120)
                    cfg['read_timeout'] = int(d.get('read_timeout') or 8)
                    cfg['concurrency'] = max(1, min(int(d.get('concurrency') or 10), 50))
                    cfg['creds'] = d.get('creds') or {}
                    prefer = d.get('ip_prefer')
                    cfg['ip_prefer'] = prefer if prefer in IP_PREFER_MODES else 'auto'
        except Exception:
            pass
        return cfg

    def save(self, cfg):
        try:
            with open(self.path, 'w', encoding='utf-8') as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            bus.log('ERROR', '[回采] 保存配置失败：%s' % e, source='RECALL')

    # ------------------------------------------------------------------ 视图
    def view(self):
        cfg = self.load()
        devices = []
        for name, dev in self.state.devices.items():
            cred = (cfg['creds'].get(name) or {})
            res = self.results.get(name) or {}
            devices.append({
                'device_name': name,
                'sn': dev.get('sn') or '',
                'model': dev.get('model') or '',
                'config_file': dev.get('config_file') or '',
                'ip': cfg['ips'].get(name) or '',
                'user': cred.get('user') or '',
                'has_pwd': bool(cred.get('pwd')),
                'state': res.get('state') or '',
                'result': res.get('result'),
                'error': res.get('error') or '',
            })
        return {
            'commands': cfg['commands'],
            'total_timeout': cfg['total_timeout'],
            'read_timeout': cfg['read_timeout'],
            'concurrency': cfg['concurrency'],
            'ip_prefer': cfg['ip_prefer'],
            'devices': devices,
            'running': self.running,
            'out_dir': self.out_dir,
        }

    def update_settings(self, data):
        cfg = self.load()
        if 'commands' in data:
            cmds = [c.strip() for c in (data.get('commands') or []) if c and c.strip()]
            cfg['commands'] = cmds or list(DEFAULT_COMMANDS)
        for key, lo, hi in (('total_timeout', 10, 1800), ('read_timeout', 1, 120), ('concurrency', 1, 50)):
            if key in data:
                try:
                    cfg[key] = max(lo, min(int(data[key]), hi))
                except Exception:
                    return {'ok': False, 'message': '%s 必须是整数' % key}
        if 'ip_prefer' in data:
            prefer = data.get('ip_prefer')
            if prefer not in IP_PREFER_MODES:
                return {'ok': False, 'message': '优先接口取值非法：%s' % prefer}
            cfg['ip_prefer'] = prefer
        self.save(cfg)
        return {'ok': True, 'message': '回采参数已保存'}

    def update_device(self, name, data):
        if name not in self.state.devices:
            return {'ok': False, 'message': '设备不存在：%s' % name}
        cfg = self.load()
        if 'ip' in data:
            cfg['ips'][name] = (data.get('ip') or '').strip()
        cred = cfg['creds'].setdefault(name, {'user': '', 'pwd': ''})
        if 'user' in data:
            cred['user'] = (data.get('user') or '').strip()
        # pwd 传空 = 保留旧密码（前端掩码框未改动时不会误清空）
        if data.get('pwd'):
            cred['pwd'] = data['pwd']
        self.save(cfg)
        return {'ok': True, 'message': '已保存 %s 的回采凭据' % name}

    def reveal_pwd(self, name):
        """按需回显单台设备的 SSH 密码。

        列表接口仍只给 has_pwd 布尔值，只有在界面上点「小眼睛」时才单独取一次明文，
        避免整表密码一次性下发到前端。
        """
        if name not in self.state.devices:
            return {'ok': False, 'pwd': '', 'message': '设备不存在：%s' % name}
        cred = (self.load()['creds'].get(name) or {})
        pwd = cred.get('pwd') or ''
        if not pwd:
            return {'ok': False, 'pwd': '', 'message': '%s 还没有保存密码' % name}
        return {'ok': True, 'pwd': pwd, 'message': ''}

    def _issued_path(self, dev):
        """下发配置路径——比对 / 凭据提取 / IP候选 的唯一入口（与 v1 同口径）。

        v9.8 铁律：设备经 TFTP 拉走配置后，服务器把 configuration/<原名>.cfg
        rename 成 end_<原名>.cfg，原文件随即不存在。只认 config_file 原名会把
        每次开局都判成「未找到下发配置」→ 比对全量漏刷（假故障）。

        候选 = end_ 前缀 + 原名（config_file 与按 SN 推导两路都算），
        命中者取 mtime 最新：第二轮开局时 end_=上轮旧配置、{SN}.cfg=本轮新配置，
        新的才是本轮真正下发的那份（end_ 已存在时 TFTP 跳过重命名，新配置留原名）。
        """
        dev = dev if isinstance(dev, dict) else {}
        sn = (dev.get('sn') or '').strip()
        fname = (dev.get('config_file') or '').strip()
        base = self.state.config_dir
        cands = []

        def _add(p):
            if p and p not in cands:
                cands.append(p)

        if fname:
            fb = os.path.basename(fname)
            if not fb.lower().startswith('end_'):
                _add(os.path.join(base, 'end_' + fb))
            _add(os.path.join(base, fb))
        if sn:
            for ext in ('.cfg', '.txt', '.conf'):
                _add(os.path.join(base, 'end_' + sn + ext))
                _add(os.path.join(base, sn + ext))
        hits = []
        for p in cands:
            try:
                if os.path.isfile(p):
                    hits.append((os.path.getmtime(p), p))
            except Exception:
                continue
        if not hits:
            return ''
        if len(hits) == 1:
            return hits[0][1]
        # mtime 新者优先；mtime 相同则按 cands 顺序（end_ 在前）取
        hits.sort(key=lambda h: (h[0], -cands.index(h[1])), reverse=True)
        return hits[0][1]

    @staticmethod
    def _iface_tier(iface):
        """接口的「管理口倾向」分级，数字越小越像专用管理口（与 v1 同口径，但 Vlan-interface1 精确匹配）。"""
        s = (iface or '').strip().lower()
        if 'm-ge' in s or 'm-gigabit' in s or s.startswith('oob'):
            return 0
        if s in ('vlan-interface1', 'vlan-interface 1'):
            return 1
        if s.startswith('loopback'):
            return 2
        if s.startswith('vlan-interface'):
            return 3
        return 4

    def _pick_ip(self, cands, prefer):
        """按全局「优先接口」从候选里挑一个；该类不存在时回退到默认管理口倾向。

        cands: [{'iface': 'Vlan-interface1', 'ip': '10.1.1.2'}, ...]
        prefer: auto / mgt / vlan1 / loopback / vlan
        """
        if not cands:
            return None
        tier = IP_PREFER_TIER.get(prefer)
        if tier is not None:
            hit = [c for c in cands if self._iface_tier(c['iface']) == tier]
            if hit:
                return hit[0]
        return min(cands, key=lambda c: self._iface_tier(c['iface']))

    def _ip_candidates(self, path):
        """读下发 .cfg，解析出所有带静态 IP 的三层口（复用 ztp_recall.extract_config_access）。"""
        try:
            with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                info = ztp_recall.extract_config_access(f.read())
            return [{'iface': c[0], 'ip': c[1]} for c in (info.get('ip_candidates') or [])]
        except Exception:
            return []

    def extract_creds(self, name):
        """从下发配置里提取 SSH 凭据 + 管理 IP（v1「从下发配置提取」按钮的等价实现）。

        管理 IP 取自 .cfg 里各三层口的静态地址，按 global 设置 ip_prefer 挑一个：
        已填过的 IP 会被本轮解析结果更新（点「提取」即视为按配置刷新），消息里注明原值。
        """
        if name not in self.state.devices:
            return {'ok': False, 'message': '设备不存在'}
        dev = self.state.devices[name]
        path = self._issued_path(dev)
        if not path or not os.path.isfile(path):
            return {'ok': False, 'message': '找不到 %s 的下发配置文件' % name}
        try:
            user, pwd = ztp_recall.extract_ssh_creds_from_cfg(path)
        except Exception as e:
            return {'ok': False, 'message': '提取失败：%s' % e}
        cands = self._ip_candidates(path)
        cfg = self.load()
        updated = {}
        if user or pwd:
            cred = cfg['creds'].setdefault(name, {'user': '', 'pwd': ''})
            if user:
                cred['user'] = user
                updated['user'] = user
            if pwd:
                cred['pwd'] = pwd
                updated['pwd'] = True
        picked = self._pick_ip(cands, cfg.get('ip_prefer') or 'auto')
        ip_note = ''
        if picked:
            old = (cfg['ips'].get(name) or '').strip()
            cfg['ips'][name] = picked['ip']
            updated['ip'] = picked['ip']
            ip_note = '（%s %s）' % (picked['iface'], picked['ip'])
            if old and old != picked['ip']:
                ip_note += '，原值 %s 已更新' % old
        self.save(cfg)
        if not updated:
            return {'ok': False, 'candidates': cands,
                    'message': '配置里没提取到明文 SSH 凭据，也没有三层口静态 IP（密文不可逆 / 未配管理口地址，需手工填写）'}
        parts = []
        if 'user' in updated:
            parts.append('账号')
        if 'pwd' in updated:
            parts.append('密码')
        if 'ip' in updated:
            parts.append('管理IP' + ip_note)
        return {'ok': True, 'message': '已提取：%s' % '、'.join(parts),
                'updated': updated, 'candidates': cands}

    # ------------------------------------------------------------------ 回采
    def _set_state(self, name, state, **kw):
        with self._lock:
            entry = self.results.setdefault(name, {})
            entry['state'] = state
            entry.update(kw)
        bus.emit('recall.progress', {'device': name, 'state': state,
                                     'result': kw.get('result'), 'error': kw.get('error') or ''},
                 source='RECALL')

    def run(self, names, compare=True):
        if self.running:
            return {'ok': False, 'message': '回采正在进行中'}
        cfg = self.load()
        todo = [n for n in names if n in self.state.devices]
        if not todo:
            return {'ok': False, 'message': '请先选择至少一台设备'}
        self.running = True
        self.stop_flag = False
        self.results = {}
        self._worker = threading.Thread(target=self._run_all, args=(todo, dict(cfg), bool(compare)), daemon=True)
        self._worker.start()
        return {'ok': True, 'message': '开始回采 %d 台设备（并发 %d）' % (len(todo), cfg['concurrency'])}

    def stop(self):
        self.stop_flag = True
        return {'ok': True, 'message': '已请求停止（进行中的设备会跑完当前这台）'}

    def _run_all(self, names, cfg, compare):
        try:
            with ThreadPoolExecutor(max_workers=cfg['concurrency']) as pool:
                futures = [pool.submit(self._run_one, name, cfg, compare) for name in names]
                for f in futures:
                    f.result()
        except Exception as e:
            bus.log('ERROR', '[回采] 批处理异常：%s' % e, source='RECALL')
        finally:
            self.running = False
            bus.emit('recall.done', {'total': len(names)}, source='RECALL')
            bus.log('INFO', '[回采] 本批 %d 台设备回采结束' % len(names), source='RECALL')

    def _run_one(self, name, cfg, compare):
        if self.stop_flag:
            self._set_state(name, '已跳过')
            return
        dev = self.state.devices[name]
        ip = (cfg['ips'].get(name) or '').strip()
        cred = cfg['creds'].get(name) or {}
        user, pwd = cred.get('user') or '', cred.get('pwd') or ''
        if not ip or not user:
            self._set_state(name, '缺凭据', error='未配置管理IP或用户名')
            return
        self._set_state(name, '回采中')
        try:
            per_cmd, raw, error, truncated = ztp_recall.ssh_recall_commands(
                ip, user, pwd, cfg['commands'], port=22,
                connect_timeout=15, read_timeout=cfg['read_timeout'],
                total_timeout=cfg['total_timeout'])
        except Exception as e:
            self._set_state(name, '失败', error=str(e))
            return
        if error and not raw:
            self._set_state(name, '失败', error=error)
            return
        # 存档原始回采（供离线复比与 Diff）
        os.makedirs(self.out_dir, exist_ok=True)
        out_path = os.path.join(self.out_dir, '%s.txt' % name)
        try:
            with open(out_path, 'w', encoding='utf-8') as f:
                f.write(raw)
        except Exception:
            pass
        if not compare:
            self._set_state(name, '已回采', output=out_path)
            return
        running_text = ztp_recall.find_config_block(per_cmd) or raw
        issued_text = ''
        issued_path = self._issued_path(dev)
        if issued_path and os.path.isfile(issued_path):
            try:
                issued_text = ztp_recall.load_issued_config(issued_path)
            except Exception:
                issued_text = ''
        result = ztp_recall.compare_configs(issued_text, running_text, expected_sysname=name)
        self._set_state(name, '完成', result=result, output=out_path,
                        error=error or ('回采可能不完整' if truncated else ''))

    # ------------------------------------------------------------------ Diff
    def diff(self, name):
        """Monaco 双栏 Diff 数据：左=下发配置，右=回采运行配置。"""
        if name not in self.state.devices:
            return {'ok': False, 'message': '设备不存在'}
        dev = self.state.devices[name]
        issued_path = self._issued_path(dev)
        issued = ''
        if issued_path and os.path.isfile(issued_path):
            try:
                with open(issued_path, 'r', encoding='utf-8', errors='ignore') as f:
                    issued = f.read()
            except Exception:
                pass
        running = ''
        out_path = os.path.join(self.out_dir, '%s.txt' % name)
        archived = os.path.isfile(out_path)
        if archived:
            try:
                with open(out_path, 'r', encoding='utf-8', errors='ignore') as f:
                    running = f.read()
            except Exception:
                pass
        res = self.results.get(name) or {}
        # has_result 只看「有没有回采过」，不看运行配置是否为空：
        # 存档文件存在（哪怕内容为空），或本次进程内已有 完成/已回采 记录，都算有结果。
        # running 仍保持原文本语义，老调用方按 running 判空的行为不变。
        has_result = archived or (res.get('state') in ('完成', '已回采'))
        return {'ok': True, 'device': name, 'issued': issued, 'running': running,
                'has_result': has_result,
                'issued_path': issued_path, 'running_path': out_path,
                'result': res.get('result')}
