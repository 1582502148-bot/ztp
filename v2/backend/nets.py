# -*- coding: utf-8 -*-
"""本机网卡与端口占用探测（工作台网卡体检 / DHCP 页刷新网卡 / 预检动作共用）。

只返回本机私有信息，不出网；psutil 缺失时退化成 socket 探测主地址。
"""

import socket


def _psutil():
    try:
        import psutil
        return psutil
    except Exception:
        return None


def list_ipv4():
    """返回 [{name, ip, netmask, mac, up, speed}]；跳过 127.0.0.1 回环。"""
    ps = _psutil()
    out = []
    if ps is not None:
        try:
            stats = ps.net_if_stats()
            for name, addrs in ps.net_if_addrs().items():
                mac, v4 = '', []
                for a in addrs:
                    if a.family == getattr(ps, 'AF_LINK', -1):
                        mac = (a.address or '').replace('-', ':').upper()
                    elif a.family == socket.AF_INET:
                        v4.append(a)
                st = stats.get(name)
                for a in v4:
                    if not a.address or a.address.startswith('127.'):
                        continue
                    out.append({
                        'name': name,
                        'ip': a.address,
                        'netmask': a.netmask or '',
                        'mac': mac,
                        'up': bool(getattr(st, 'isup', True)) if st is not None else True,
                        'speed': int(getattr(st, 'speed', 0) or 0) if st is not None else 0,
                    })
        except Exception:
            out = []
    if not out:
        # 回退：UDP connect 拿到出口地址（不真的发包）
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(('8.8.8.8', 80))
                ip = s.getsockname()[0]
            finally:
                s.close()
            out.append({'name': 'default', 'ip': ip, 'netmask': '', 'mac': '',
                        'up': True, 'speed': 0})
        except Exception:
            pass
    out.sort(key=lambda x: (not x['up'], x['name'].lower(), x['ip']))
    return out


def primary_ip():
    """优先 192.168 / 10. / 172.16-31 的内网地址，其次第一个可用地址。"""
    ips = [n for n in list_ipv4() if n.get('ip')]
    for prefix in ('192.168.', '10.', '172.'):
        for n in ips:
            if n['ip'].startswith(prefix):
                return n['ip'], n['name']
    if ips:
        return ips[0]['ip'], ips[0]['name']
    return '', ''


def port_owner(port, proto='udp'):
    """查 UDP/TCP 端口占用进程；返回 {ok, message, hits}。"""
    port = int(port or 0)
    ps = _psutil()
    if ps is None:
        return {'ok': False, 'message': '未安装 psutil，无法枚举占用进程（可手动 netstat -ano 排查）'}
    kind = 'udp4' if proto == 'udp' else 'tcp4'
    try:
        conns = ps.net_connections(kind=kind)
    except Exception as e:
        return {'ok': False, 'message': '枚举端口失败（通常需要管理员权限）：%s' % e}
    hits, seen = [], set()
    for c in conns:
        try:
            if not c.laddr or c.laddr.port != port or not c.pid or c.pid in seen:
                continue
        except Exception:
            continue
        seen.add(c.pid)
        try:
            pname = ps.Process(c.pid).name()
        except Exception:
            pname = '?'
        hits.append({'pid': c.pid, 'name': pname,
                     'addr': '%s:%d' % (c.laddr.ip or '0.0.0.0', c.laddr.port)})
    if not hits:
        return {'ok': False,
                'message': '端口 %d 未发现占用进程（可能是其他用户会话或权限不足）' % port}
    text = '、'.join('%s(PID %d)' % (h['name'], h['pid']) for h in hits)
    return {'ok': True, 'message': '端口 %d 被占用：%s' % (port, text), 'hits': hits}
