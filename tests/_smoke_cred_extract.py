#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""凭据提取纯函数冒烟（ztp_recall.extract_ssh_creds_from_cfg）。

覆盖：
  1. 典型 V7 配置（simple 明文）
  2. V5 老格式（无 class，多个 local-user，无 user-role）
  3. 多用户时选优（network-admin 优先）
  4. 全部 hash/cipher（不可逆 → 返回 (None, None)）
  5. simple 但 service-type 不是 ssh（仍能取，不强依赖）
  6. 完全无 local-user（→ (None, None)）
  7. 用户贴的混合配置（class man、authorization-attribute user-role network-admin、simple 密码）
  8. 文件不存在（→ (None, None)）
"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ztp_recall import extract_ssh_creds_from_cfg


CASES = []


def add(name, text, expected):
    CASES.append((name, text, expected))


add('1. V7 simple',
    """\
local-user admin class manage
 password simple h3c@123.com
 service-type ssh
 authorization-attribute user-role network-admin
""",
    ('admin', 'h3c@123.com'))

add('2. V5 老格式无 class',
    """\
local-user admin
 password simple oldpass
 service-type ssh
 authorization-attribute level 3
""",
    ('admin', 'oldpass'))

add('3. 多用户选优(network-admin)',
    """\
local-user viewer class manage
 password simple viewer_pwd
 service-type ssh
 authorization-attribute user-role network-operator
#
local-user admin class manage
 password simple admin_pwd
 service-type ssh
 authorization-attribute user-role network-admin
""",
    ('admin', 'admin_pwd'))

add('4. 全部 hash(不可逆)',
    """\
local-user admin class manage
 password hash $h$6$abcd
 service-type ssh
 authorization-attribute user-role network-admin
""",
    (None, None))

add('5. simple 但 service-type=telnet(不强依赖)',
    """\
local-user admin class manage
 password simple telnet_only
 service-type telnet
 authorization-attribute user-role network-admin
""",
    ('admin', 'telnet_only'))

add('6. 完全无 local-user',
    """\
sysname SW-X
interface GE1/0/1
 port link-mode bridge
""",
    (None, None))

add('7. 用户贴的混合(class man + plain 别名)',
    """\
local-user admin class man
password simple h3c@123.com
service-type ssh
authorization-attribute user-role network-admin
""",
    ('admin', 'h3c@123.com'))

add('8. plain 别名而非 simple',
    """\
local-user admin class manage
 password plain plain_pwd_2026
 service-type ssh
 authorization-attribute user-role network-admin
""",
    ('admin', 'plain_pwd_2026'))


def main():
    fails = 0
    for i, (name, text, expected) in enumerate(CASES, 1):
        # 写到临时文件
        with tempfile.NamedTemporaryFile(mode='w', suffix='.cfg',
                                         encoding='utf-8', delete=False) as f:
            f.write(text)
            tmp = f.name
        try:
            got = extract_ssh_creds_from_cfg(tmp)
        finally:
            try:
                os.unlink(tmp)
            except Exception:
                pass
        ok = got == expected
        marker = 'OK ' if ok else 'FAIL'
        print('[{}] {} -> got={}, expect={}'.format(marker, name, got, expected))
        if not ok:
            fails += 1

    # 9. 文件不存在
    got = extract_ssh_creds_from_cfg('Z:/nonexistent/path/__never__.cfg')
    if got == (None, None):
        print('[OK ] 9. 文件不存在 -> (None, None)')
    else:
        print('[FAIL] 9. 文件不存在 -> got={}'.format(got))
        fails += 1

    if fails:
        print('FAILED: {}'.format(fails))
        sys.exit(1)
    print('ALL {} CASES PASSED'.format(len(CASES) + 1))


if __name__ == '__main__':
    main()