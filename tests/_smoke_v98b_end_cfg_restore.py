# -*- coding: utf-8 -*-
"""v9.8b 冒烟：end_<原名>.cfg 是原始配置的唯一副本，任何清理动作都只能「回滚/归档」，绝不删除。

风险背景：_maybe_rename_after_download 用 os.rename（不是拷贝），设备一拉走配置，
磁盘上就只剩 end_<原名>.cfg。原「清空已下发标记 / 删除设备」对它执行 os.remove，
等于把用户 24 份配置源文件永久删掉（沙箱删除无回收站）。

验证范围：
  ① 回滚：仅 end_ 时还原成原名，内容字节级一致
  ② 冲突归档：原名已存在时 end_ 进 _archive_end/<时间戳>_end_X.cfg，两边都在
  ③ 按 SN 过滤：只动目标 SN，其余 end_ 文件不动
  ④ 自定义文件名（config_file ≠ SN）也能正确回滚
  ⑤ 幂等：无 end_ 文件时返回 (0, 0) 且不抛异常
  ⑥ clear_deployed_markers 端到端：清零后配置全部回到可下发状态
  ⑦ _find_config_file_for_sn：只剩 end_ 时返回 end_ 名（避免 TFTP 404）
  ⑧ 源码静态：清理路径里不再出现针对 end_ 的 os.remove
"""
import os
import sys
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ztp_integrated_tool as app

FAILS = []
TOTAL = [0]


def check(label, cond, detail=''):
    TOTAL[0] += 1
    ok = bool(cond)
    if not ok:
        FAILS.append(label)
    print(('  ✅ ' if ok else '  ❌ ') + label + ((': ' + detail) if detail else ''))
    return ok


def make_stub(root):
    class Stub(app.ZTPIntegratedTool):
        def __init__(self, r):
            self.tftp_root_dir = r
            self.config_dir = os.path.join(r, 'configuration')
            self._log = []
            os.makedirs(self.config_dir, exist_ok=True)

        def log_message(self, msg):
            self._log.append(msg)

        def refresh_device_statuses(self):
            return None

    return Stub(root)


def new_root(tag):
    root = tempfile.mkdtemp(prefix='v98b_%s_' % tag)
    os.makedirs(os.path.join(root, 'configuration'), exist_ok=True)
    return root


def put(root, name, body):
    p = os.path.join(root, 'configuration', name)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(body)
    return p


def read(root, name):
    p = os.path.join(root, 'configuration', name)
    return open(p, encoding='utf-8').read() if os.path.isfile(p) else None


BODY = 'sysname SW-1\nlocal-user admin class manage\n password simple h3c@123.com\n'
SN = '219801A0WJ820BE0000F'

print('== ① 回滚：仅 end_ 存在时还原成原名，内容不丢 ==')
root = new_root('a')
put(root, 'end_%s.cfg' % SN, BODY)
stub = make_stub(root)
r, a = stub._restore_end_cfg_files(None)
check('回滚 1 个 / 归档 0 个', (r, a) == (1, 0), '(%d, %d)' % (r, a))
check('end_ 文件已消失', not os.path.isfile(os.path.join(root, 'configuration', 'end_%s.cfg' % SN)))
check('原名文件已生成且内容一致', read(root, '%s.cfg' % SN) == BODY)
check('没有产生 _archive_end 目录', not os.path.isdir(os.path.join(root, 'configuration', '_archive_end')))
shutil.rmtree(root, ignore_errors=True)

print('\n== ② 冲突归档：原名已存在时 end_ 进 _archive_end，两边都保留 ==')
root = new_root('b')
put(root, 'end_%s.cfg' % SN, BODY)          # 上轮下发的
put(root, '%s.cfg' % SN, 'sysname SW-NEW\n')  # 用户新放的本轮配置
stub = make_stub(root)
r, a = stub._restore_end_cfg_files(None)
check('回滚 0 个 / 归档 1 个', (r, a) == (0, 1), '(%d, %d)' % (r, a))
check('新配置未被覆盖', read(root, '%s.cfg' % SN) == 'sysname SW-NEW\n')
arch_dir = os.path.join(root, 'configuration', '_archive_end')
arch_files = os.listdir(arch_dir) if os.path.isdir(arch_dir) else []
check('归档目录生成 1 个文件', len(arch_files) == 1, str(arch_files))
check('归档文件名含时间戳与 end_ 标记',
      arch_files and arch_files[0].endswith('_end_%s.cfg' % SN) and arch_files[0][:8].isdigit(),
      str(arch_files))
check('归档内容 = 上轮配置（没丢）',
      arch_files and open(os.path.join(arch_dir, arch_files[0]), encoding='utf-8').read() == BODY)
shutil.rmtree(root, ignore_errors=True)

print('\n== ③ 按 SN 过滤：只动目标 SN ==')
root = new_root('c')
put(root, 'end_%s.cfg' % SN, BODY)
put(root, 'end_OTHER0000000000.cfg', BODY)
stub = make_stub(root)
n = stub._restore_end_cfg_for_sn(SN)
check('只处理 1 个', n == 1, str(n))
check('目标已回滚成原名', read(root, '%s.cfg' % SN) == BODY)
check('其它 SN 的 end_ 文件原样保留', read(root, 'end_OTHER0000000000.cfg') == BODY)
shutil.rmtree(root, ignore_errors=True)

print('\n== ④ 自定义文件名（config_file ≠ SN）也能回滚 ==')
root = new_root('d')
put(root, 'end_sw-core-01.cfg', BODY)
stub = make_stub(root)
r, a = stub._restore_end_cfg_files(None)
check('自定义名回滚成功', read(root, 'sw-core-01.cfg') == BODY, 'r=%d a=%d' % (r, a))
shutil.rmtree(root, ignore_errors=True)

print('\n== ⑤ 幂等：无 end_ 文件时 (0,0) 且不抛异常 ==')
root = new_root('e')
put(root, '%s.cfg' % SN, BODY)
stub = make_stub(root)
r, a = stub._restore_end_cfg_files(None)
check('无 end_ 时返回 (0, 0)', (r, a) == (0, 0), '(%d, %d)' % (r, a))
check('原配置不受影响', read(root, '%s.cfg' % SN) == BODY)
shutil.rmtree(root, ignore_errors=True)

print('\n== ⑥ clear_deployed_markers 端到端 ==')
root = new_root('f')
for i in range(3):
    put(root, 'end_SN%02d.cfg' % i, BODY)
stub = make_stub(root)
stub.clear_deployed_markers()
ok_cnt = sum(1 for i in range(3) if read(root, 'SN%02d.cfg' % i) == BODY)
check('3 份配置全部回滚为可下发状态', ok_cnt == 3, '实际 %d/3' % ok_cnt)
check('日志说明是回滚而非删除', any('回滚' in m for m in stub._log), str(stub._log[:2]))
shutil.rmtree(root, ignore_errors=True)

print('\n== ⑦ _find_config_file_for_sn 兼容 end_ ==')
root = new_root('g')
put(root, 'end_%s.cfg' % SN, BODY)
stub = make_stub(root)
stub.config_dir = os.path.join(root, 'configuration')
name = stub._find_config_file_for_sn(SN)
check('只剩 end_ 时返回 end_ 文件名', name == 'end_%s.cfg' % SN, str(name))
check('日志提示已开局需先清标记', any('已开局过' in m for m in stub._log), str(stub._log[:1]))
put(root, '%s.cfg' % SN, BODY)  # 回滚后再找
name2 = stub._find_config_file_for_sn(SN)
check('原名存在时仍优先返回原名', name2 == '%s.cfg' % SN, str(name2))
shutil.rmtree(root, ignore_errors=True)

print('\n== ⑧ 源码静态：清理路径不再 os.remove end_ 文件 ==')
_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# v2 起 end_ 回滚实现抽到 device_assets.py，静态断言改指实现模块（主程序只剩委托）
with open(os.path.join(_root, 'device_assets.py'), encoding='utf-8') as f:
    assets_src = f.read()
with open(os.path.join(_root, 'ztp_integrated_tool.py'), encoding='utf-8') as f:
    content = f.read()
i = assets_src.find('def restore_end_cfg_files(self')
seg = assets_src[i:assets_src.find('\n    def restore_end_cfg_for_sn', i)]
# 只匹配「调用形式」os.remove( ，避免命中 docstring/注释里提到的 os.remove 字样
check('restore_end_cfg_files 只 rename 不 remove', 'os.rename(' in seg and 'os.remove(' not in seg)
i2 = content.find('def clear_deployed_markers(self')
seg2 = content[i2:content.find('\n    def create_model_tab', i2)]
check('clear_deployed_markers 不再 os.remove', 'os.remove(' not in seg2)
check('全局无 _delete_end_cfg_for_sn 残留调用',
      (content + assets_src).count('_delete_end_cfg_for_sn') <= 1)  # 仅注释里提到旧名

print('\n== 总结 ==')
if FAILS:
    print('❌ 失败 %d 项: %s' % (len(FAILS), '; '.join(FAILS)))
    sys.exit(1)
print('✅ v9.8b end_ 配置回滚/归档全部通过（{} 项）'.format(TOTAL[0]))
