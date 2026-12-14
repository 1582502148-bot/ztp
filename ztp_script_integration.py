#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ZTP脚本集成模块
用于将ZTP脚本功能集成到主工具中
"""

from datetime import datetime
import os


def _normalize_field(value):
    """清洗设备信息字段：空/NaN/None/null 统一转为空字符串。"""
    if value is None:
        return ""
    s = str(value).strip()
    if s.lower() in ("nan", "none", "null", ""):
        return ""
    return s


def create_ztp_script_content(device_info, model_info, server_ip="172.16.0.1", config_dir="configuration"):
    """
    创建完整的ZTP脚本内容
    
    Args:
        device_info: 设备信息字典，包含sn, model, version_file, patch_file等
        model_info: 型号信息字典，包含升级命令模板等
        server_ip: 文件服务器IP地址
        config_dir: 配置文件目录
    
    Returns:
        str: 完整的ZTP脚本内容
    """
    
    device_sn = _normalize_field(device_info.get('sn', ''))
    device_model = _normalize_field(device_info.get('model', ''))
    version_file = _normalize_field(device_info.get('version_file', ''))
    patch_file = _normalize_field(device_info.get('patch_file', ''))

    # 配置文件名基于SN
    config_file = f"{device_sn}.cfg" if device_sn else "default.cfg"

    # 获取型号相关的升级信息
    # 如果设备管理里没有指定版本文件，则不应进行版本比较和升级
    upgrade_ipe_filename = version_file
    if upgrade_ipe_filename:
        target_system_version = _normalize_field(model_info.get('default_version', ''))
    else:
        target_system_version = ''
    upgrade_patch_filename = patch_file

    # 从型号管理(model_info)提取各命令模板，并将其中的具体文件名替换为占位符 {ipe}/{patch}
    # 生成的脚本在运行时按"当前版本 vs 目标版本"的决策来填充；
    # 不同型号(交换机/防火墙)可在此配置不同命令，连 flash:/ 与 cfa0:/ 介质差异也能通过型号命令解决。
    def _templatize(cmd, ipe, patch):
        c = cmd or ''
        if ipe and ipe in c:
            c = c.replace(ipe, '{ipe}')
        if patch:
            import re as _re
            c = _re.sub(_re.escape(patch), '{patch}', c, flags=_re.IGNORECASE)
        return c

    raw_upgrade_cmd = model_info.get('upgrade_command', 'boot-loader file flash:/{ipe} all main')
    raw_patch_cmd = model_info.get('patch_command', 'install activate patch flash:/{patch} all main')
    raw_combined = model_info.get('upgrade_with_patch_command', '')
    raw_commit_cmd = model_info.get('commit_command', 'install commit')
    raw_reboot_cmd = model_info.get('reboot_command', 'reboot force')

    upgrade_cmd = _templatize(raw_upgrade_cmd, upgrade_ipe_filename, upgrade_patch_filename)
    patch_cmd = _templatize(raw_patch_cmd, upgrade_ipe_filename, upgrade_patch_filename)
    # 合一命令: 优先用型号管理显式配置，否则由 upgrade_command 推导(在 ipe 后插入 patch 段)
    if raw_combined:
        upgrade_with_patch_cmd = _templatize(raw_combined, upgrade_ipe_filename, upgrade_patch_filename)
    else:
        # 沿用 upgrade_command 中的介质前缀(flash:/ 或 cfa0:/ 等)，避免混用介质
        import re as _re2
        _m = _re2.search(r'([A-Za-z0-9_]+:/)\{ipe\}', upgrade_cmd)
        _media = _m.group(1) if _m else 'flash:/'
        _patch_seg = 'patch ' + _media + '{patch}'
        derived = upgrade_cmd.replace('{ipe} all main', '{ipe} ' + _patch_seg + ' all main')
        if derived == upgrade_cmd:
            derived = upgrade_cmd.replace('{ipe} main', '{ipe} ' + _patch_seg + ' main')
        upgrade_with_patch_cmd = derived
    commit_cmd = raw_commit_cmd
    reboot_cmd = raw_reboot_cmd

    script_template = f'''#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ZTP (Zero Touch Provisioning) 自动化脚本
设备: {device_info.get('device_name', 'Unknown')}
型号: {device_model}
SN: {device_sn}
生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""

import os
import re
import sys
import time
import comware # 导入comware模块

LOG_PREFIX = "ZTP_脚本_PYTHON: "

# --- 设备配置信息 ---
DEVICE_SN = "{device_sn}"
DEVICE_MODEL = "{device_model}"
TARGET_SYSTEM_VERSION = "{target_system_version}"
UPGRADE_IPE_FILENAME = "{upgrade_ipe_filename}"
UPGRADE_PATCH_FILENAME = "{upgrade_patch_filename}"
CONFIG_FILENAME = "{config_file}"

# 型号管理中的命令模板(运行时按 {{ipe}}/{{patch}} 占位符填充)，保证不同设备命令可定制
UPGRADE_CMD_TEMPLATE = "{upgrade_cmd}"
UPGRADE_WITH_PATCH_CMD_TEMPLATE = "{upgrade_with_patch_cmd}"
PATCH_CMD_TEMPLATE = "{patch_cmd}"
COMMIT_CMD_TEMPLATE = "{commit_cmd}"
REBOOT_CMD_TEMPLATE = "{reboot_cmd}"

# 服务器配置
FILE_SERVER_IP = os.getenv("ZTP_FILE_SERVER_IP", "{server_ip}")
FILE_SERVER_PROTOCOL = "tftp"
CONFIG_DIR = "configuration"
# ------------------------------

def log_message(message):
    """简单的日志函数，将信息输出到标准输出"""
    print("{{}}{{}}" .format(LOG_PREFIX, message))

def execute_command(command):
    """执行Comware系统命令并返回输出"""
    log_message("执行Comware命令: {{}}".format(command))
    try:
        cli_obj = comware.CLI(command=command, do_print=False)
        output_lines = cli_obj.get_output()
        output = "\\n".join(output_lines)
        log_message("命令标准输出:\\n{{}}".format(output))
        
        # 检查命令执行错误
        error_keywords = ["Error:", "Invalid parameter", "% Unrecognized command", "% Incomplete command"]
        for keyword in error_keywords:
            if keyword in output:
                log_message("命令执行在输出中指示错误: {{}}".format(keyword))
                return None
        
        if "Failed" in output:
            if not any(x in output for x in ["DEVICE_NAME", "DEVICE_SERIAL_NUMBER", "MAC_ADDRESS"]):
                log_message("命令执行在输出中指示错误: Failed")
                return None
        
        return output
    except Exception as e:
        log_message("Comware命令执行期间发生意外错误: {{}}".format(e))
        return None

def get_device_sn():
    """获取设备序列号"""
    log_message("尝试获取设备SN...")
    output = execute_command("display device manuinfo")
    if output:
        match = re.search(r"DEVICE_SERIAL_NUMBER\\s*:\\s*(\\S+)", output)
        if match:
            sn = match.group(1)
            log_message("成功提取SN: {{}}".format(sn))
            return sn
        
        # 备选模式匹配
        sn_patterns = [
            r"(?:Serial Number|序列号|SN)\\s*[:#]\\s*(\\S+)",
            r"\\b([A-Z0-9]{{15,}})\\b",
            r"\\b(\\d{{6}}[A-Z]\\d[A-Z]\\d{{5}}[A-Z])\\b"
        ]
        
        for pattern in sn_patterns:
            match = re.search(pattern, output)
            if match:
                sn = match.group(1)
                log_message("使用备选模式成功提取SN: {{}}".format(sn))
                return sn
        
        log_message("在 'display device manuinfo' 输出中未找到序列号.")
        log_message("完整输出内容:\\n{{}}".format(output))
    else:
        log_message("未能从 'display device manuinfo' 获取输出.")
    return None

def extract_version_token(name):
    """从文件名或版本字符串提取版本号主标记，用于归一化比较。
    'R' 代表 Release，只是前缀；比较时去掉 R，只比对后面的数字(及可选后缀)。
    例:
      WX2510H-CMW710-R5480.ipe -> 5480
      R8307P10 (文件名/display 标记) -> 8307P10
      Release 5480 (display version 解析结果) -> 5480
      R6555P01 -> 6555P01
    去掉 R 后，同一版本的多种写法归一为同一个标记，避免误判需要升级。
    """
    if not name:
        return ""
    # 优先匹配 R+数字+可选后缀，并去掉开头的 R
    m = re.search(r"(?i)R(\d+[A-Z0-9]*)", name)
    if m:
        return m.group(1).upper()
    # 没有 R 前缀时，直接取数字+可选后缀(例如 display version 解析出的 5480)
    m2 = re.search(r"(\d+[A-Za-z0-9]*)", name)
    return m2.group(1).upper() if m2 else (name or "").upper()


def get_current_version_info():
    """获取当前设备版本和补丁信息"""
    log_message("尝试获取当前设备版本和补丁信息...")
    current_system_version = None
    current_patch_version = None

    version_output = execute_command("display version")
    if version_output:
        # 从 Slot 1 的 Release Version 获取系统版本
        slot_release_match = re.search(r"Slot \\d+:\\s*(?:\\n.*?)*Release Version\\s*:\\s*\\S+-(\\w+)", version_output, re.MULTILINE)
        if slot_release_match:
            current_system_version = slot_release_match.group(1)
            log_message("当前系统版本 (来自插槽信息发布版本): {{}}".format(current_system_version))
        else:
            # 从顶部的 Comware Software行获取
            comware_release_match = re.search(r"H3C Comware Software, Version \\S+, Release (\\S+)", version_output)
            if comware_release_match:
                current_system_version = comware_release_match.group(1)
                log_message("当前系统版本 (来自Comware软件行): {{}}".format(current_system_version))
            else:
                log_message("无法使用主要模式从 'display version' 输出中解析系统版本.")

        # 获取补丁版本
        slot_patch_match = re.search(r"Slot \\d+:\\s*(?:\\n.*?)*Patch Version\\s*:\\s*(\\S+)", version_output, re.MULTILINE)
        if slot_patch_match:
            current_patch_version = slot_patch_match.group(1)
            log_message("当前补丁版本 (来自插槽信息补丁版本): {{}}".format(current_patch_version))
        else:
            patch_image_list_match = re.search(r"Patch image\\(s\\) list:(?:\\n.*?)\\s*flash:/\\S+patch\\S+\\.bin,\\s*version:\\s*(\\S+)", version_output, re.MULTILINE | re.IGNORECASE)
            if patch_image_list_match:
                current_patch_version = patch_image_list_match.group(1)
                log_message("当前补丁版本 (来自补丁镜像列表): {{}}".format(current_patch_version))
            else:
                log_message("未找到补丁版本或无法使用主要模式从 'display version' 输出中解析.")
    else:
        log_message("获取 'display version' 输出失败.")
    
    return current_system_version, current_patch_version

def verify_file_downloaded(local_filename):
    """校验文件是否真实落到 flash（comware.Transfer 对象创建成功不代表传输成功）"""
    if local_filename.startswith("flash:/"):
        check_name = local_filename[7:]
    elif local_filename.startswith("flash:"):
        check_name = local_filename[6:]
    else:
        check_name = local_filename

    # 方法1: 用 os.listdir 检查 flash 根目录列表（最可靠，可避开 execute_command 输出缓存干扰）
    try:
        files = os.listdir("flash:/")
        if check_name in files:
            log_message("文件存在性校验通过 (os.listdir): {{}}".format(local_filename))
            return True
    except Exception as e:
        log_message("os.listdir 校验异常: {{}}".format(e))

    # 方法2: os.path.isfile
    try:
        if os.path.isfile("flash:/" + check_name):
            log_message("文件存在性校验通过 (os.path.isfile): {{}}".format(local_filename))
            return True
    except Exception as e:
        log_message("os.path.isfile 校验异常: {{}}".format(e))

    # 方法3: dir 命令；使用 cli_raw 避免 NULL 异常，并要求输出中确实出现文件名
    output = cli_raw("dir flash:/{{}}".format(check_name), quiet=True)
    if output:
        lower_output = output.lower()
        if (check_name.lower() in lower_output and
                not any(err in lower_output for err in ["no such file", "doesn't exist", "does not exist", "not found", "找不到"])):
            log_message("文件存在性校验通过 (dir): {{}}".format(local_filename))
            return True

    log_message("文件存在性校验失败: {{}} 未在 flash 中找到".format(local_filename))
    return False

def download_file(remote_filename, local_filename):
    """下载文件并校验是否真实落盘；失败时重试，并可选 fallback 到 HTTP"""
    # H3C 不同版本 comware.Transfer 行为不同：
    # - 新版：构造对象后需显式调用 .transfer() 才执行传输
    # - 旧版：构造对象即开始传输，无 .transfer() 方法
    # destination 参数在本设备上要求 flash:/ 前缀，故保留原样。
    log_message("开始从 {{}} 服务器 {{}} 下载 {{}} 到 {{}}".format(
        FILE_SERVER_PROTOCOL, FILE_SERVER_IP, remote_filename, local_filename))

    # 优先用配置协议，若失败再尝试 HTTP（HTTP 文件服务器也按 TFTP 根目录提供文件）
    protocols_to_try = [FILE_SERVER_PROTOCOL]
    if FILE_SERVER_PROTOCOL != "http":
        protocols_to_try.append("http")

    for protocol in protocols_to_try:
        for retry in range(3):
            log_message("[尝试 {{}}/3] 使用 {{}} 下载 {{}}".format(retry + 1, protocol, remote_filename))
            try:
                transfer = comware.Transfer(protocol, FILE_SERVER_IP, remote_filename, local_filename)
                log_message("{{}} 传输对象已创建".format(protocol.upper()))

                transfer_result = True
                if hasattr(transfer, "transfer"):
                    try:
                        transfer_result = transfer.transfer()
                        log_message("{{}} transfer() 结果: {{}}".format(protocol.upper(), transfer_result))
                    except Exception as te:
                        log_message("调用 transfer() 失败: {{}}".format(te))
                        transfer_result = False
                else:
                    log_message("Transfer 对象无 transfer() 方法，以对象创建视为传输成功")

                # 显式释放对象，避免 socket/句柄占用影响下一次传输
                try:
                    del transfer
                except Exception:
                    pass

                # 关键：对象创建/transfer() 成功不代表文件真的到了 flash，必须做存在性校验
                if transfer_result and verify_file_downloaded(local_filename):
                    log_message("成功下载 {{}} 到 {{}}".format(remote_filename, local_filename))
                    return True

                log_message("{{}} 下载 {{}} 对象返回成功，但 flash 中无文件，继续重试".format(
                    protocol.upper(), remote_filename))
            except Exception as e:
                log_message("使用 {{}} 下载 {{}} 失败: {{}}".format(protocol, remote_filename, e))

            if retry < 2:
                log_message("等待 2 秒后重试...")
                time.sleep(2)

    log_message("{{}} 下载 {{}} 最终失败".format(FILE_SERVER_PROTOCOL.upper(), remote_filename))
    return False

# ------------------------------
# 交互确认(Y/N)统一处理
# ------------------------------

# 一条升级命令可能触发多次确认，例如:
#   This command will set the main startup software images. Continue? [Y/N]:
#   Do you want to delete cfa0:/xxx.ipe now? [Y/N]:
# 不同设备/版本提示次数不同，因此统一连续应答多次 Y。
CONFIRM_ANSWER_TIMES = 6

# boot-loader 回显中出现以下任一标志即可判定设置成功
BOOT_SUCCESS_MARKERS = [
    "decompression completed",
    "passed all examinations",
    "will be used as the main startup",
    "add images to slot",
]


def cli_raw(command, quiet=False):
    """下发命令串并返回输出文本(不做错误判定)。

    与 execute_command 的区别: 不因 NULL 返回或错误关键字判失败，
    专用于 boot-loader/install/确认应答这类可能无输出或抛 NULL 的命令。
    """
    try:
        cli_obj = comware.CLI(command=command, do_print=False)
        output_lines = cli_obj.get_output()
        if output_lines is None:
            return ""
        if isinstance(output_lines, (list, tuple)):
            return "\\n".join(output_lines)
        return "{{}}".format(output_lines)
    except Exception as e:
        if not quiet:
            log_message("命令返回 NULL 或空输出(通常为正常表象): {{}}".format(e))
        return ""


def answer_confirmations(times=CONFIRM_ANSWER_TIMES):
    """对所有可能出现的交互确认提示统一应答 Y(提示可能出现多次)。

    - 连续应答可覆盖同一条命令触发的多轮 [Y/N] 提示。
    - 没有待应答提示时，Y 只会被当作无法识别的命令忽略，不改变设备状态，安全幂等。
    """
    collected = []
    for _index in range(times):
        out = cli_raw("Y", quiet=True)
        if out:
            collected.append(out)
    text = "\\n".join(collected)
    if text.strip():
        log_message("交互确认(Y)应答输出:\\n{{}}".format(text))
    return text


def output_indicates_boot_success(output):
    """根据命令回显判断 boot-loader 是否已成功设置"""
    if not output:
        return False
    lower_output = output.lower()
    for marker in BOOT_SUCCESS_MARKERS:
        if marker in lower_output:
            log_message("boot-loader 回显包含成功标志: {{}}".format(marker))
            return True
    return False


def _normalize_boot_output(text):
    """压缩空白，便于比较 boot-loader 状态是否发生变化"""
    if not text:
        return ""
    return re.sub(r"\\s+", " ", text).strip()


def verify_boot_loader_set(ipe_filename, before_output="", ipe_was_present=False):
    """校验 boot-loader 是否已真正将目标 ipe 设为下次启动

    ipe 会被 Comware 解包成 .bin，命名分两类:
      - 部分平台解包出以版本号命名的 .bin -> 可用 ipe 基础名直接匹配
      - WX 等平台解包出 boot.bin / system.bin -> 名称不含版本号，需靠
        "ipe 被按提示删除" 或 "boot-loader 状态发生变化" 来判定
    """
    output = execute_command("display boot-loader")
    if not output:
        log_message("无法获取 boot-loader 状态，无法校验")
        return False

    base = ipe_filename
    if base.lower().endswith(".ipe"):
        base = base[:-4]
    # 基础名(如 WX2510H-CMW710-R5480)会出现在 Next main startup 的 .bin 路径中
    # 设备回显可能把文件名小写，故做大小写不敏感匹配
    if base in output or base.lower() in output.lower():
        log_message("校验通过: display boot-loader 已包含目标镜像 ({{}})".format(base))
        return True

    # 条件2: ipe 已按设备提示被删除 -> 说明校验/解压/设置流程已完整走完
    #（"Do you want to delete xxx.ipe now?" 只会在镜像成功设置后才出现）
    if ipe_was_present and not verify_file_downloaded("flash:/" + ipe_filename):
        log_message("校验通过: 升级文件已按设备提示删除，说明镜像已成功解包并设置为启动镜像")
        return True

    # 条件3: boot-loader 状态相比升级前发生了变化
    #（WX 等平台 ipe 解包出的是 boot.bin/system.bin，名称不含版本号，只能靠状态变化判断）
    if before_output and _normalize_boot_output(output) != _normalize_boot_output(before_output):
        log_message("校验通过: boot-loader 状态相比升级前已发生变化")
        return True

    # 兜底：解析 Next main startup 镜像路径，确认其存在于 flash
    m = re.search(r"Next main startup software image[s]?:\\s*(?:Image URL:\\s*(\\S+))", output)
    if not m:
        m = re.search(r"Next main startup.*?Image URL:\\s*(\\S+)", output, re.DOTALL)
    if m:
        img = m.group(1)
        if verify_file_downloaded(img):
            log_message("校验通过: 下次启动镜像 {{}} 已存在于 flash".format(img))
            return True

    log_message("校验失败: display boot-loader 未确认目标镜像已设置，当前状态:\\n{{}}".format(output))
    return False


def finish_upgrade(ipe_filename, reboot_needed):
    """升级设置成功后的收尾: 按需重启(使用型号管理里的重启命令)"""
    log_message("系统软件 {{0}} 已成功设置为下次启动文件.".format(ipe_filename))
    if reboot_needed:
        log_message("准备重启设备以完成系统升级...")
        cli_raw(REBOOT_CMD_TEMPLATE)
        answer_confirmations(2)
        log_message("重启命令已发送. 脚本将退出.")
        sys.exit(0)
    return True


def run_boot_loader(boot_cmd, ipe_filename, reboot_needed):
    """执行 boot-loader 命令(可能已含 patch 关键字)，对所有 [Y/N] 确认统一应答 Y。

    先按 boot_cmd 下发并校验；不通过则把 'all main' 换 'slot 1 main' 重试一次。
    boot_cmd 由调用方按型号命令模板填充，例如:
      boot-loader file flash:/S6800G-CMW710-R8307P10.ipe all main
      boot-loader file flash:/S6800G-CMW710-R8307P10.ipe patch flash:/s6800g-...hs10.bin all main
    """
    log_message("开始系统软件升级，升级文件: {{0}}".format(ipe_filename))
    before_output = execute_command("display boot-loader") or ""
    ipe_was_present = verify_file_downloaded("flash:/" + ipe_filename)

    variants = [boot_cmd]
    if " all main" in boot_cmd:
        variants.append(boot_cmd.replace(" all main", " slot 1 main"))

    for index in range(len(variants)):
        cmd = variants[index]
        # ipe 已被设备按提示删除则无法再重试，直接做最终校验
        if index > 0 and ipe_was_present and not verify_file_downloaded("flash:/" + ipe_filename):
            log_message("升级文件已不在存储介质中(设备按提示删除)，停止重试并做最终校验")
            break
        log_message("执行 boot-loader 命令: {{0}}".format(cmd))
        output = cli_raw(cmd) + "\\n" + answer_confirmations()
        if output.strip():
            log_message("boot-loader 命令回显:\\n{{0}}".format(output))
        if output_indicates_boot_success(output) or verify_boot_loader_set(ipe_filename, before_output, ipe_was_present):
            if reboot_needed:
                return finish_upgrade(ipe_filename, True)
            return True
        log_message("第 {{0}} 次设置尝试未确认成功，继续尝试下一种方式...".format(index + 1))

    if verify_boot_loader_set(ipe_filename, before_output, ipe_was_present):
        if reboot_needed:
            return finish_upgrade(ipe_filename, True)
        return True
    log_message("设置下次启动文件 {{0}} 失败，请手动执行 display boot-loader 检查.".format(ipe_filename))
    return False

def install_patch(patch_cmd_template, commit_cmd, patch_filename, reboot_needed):
    """安装补丁: install activate patch ... + install commit (不碰 boot-loader)。

    适用于"系统版本已是最新、仅补丁不一致"的场景；补丁需 commit 才能正常生效。
    命令来自型号管理模板(patch_cmd_template / commit_cmd)，支持不同设备命令差异。
    """
    log_message("开始安装补丁，补丁文件: {{0}}".format(patch_filename))

    patch_command = patch_cmd_template.format(patch=patch_filename)
    log_message("执行补丁安装命令: {{0}}".format(patch_command))
    result = cli_raw(patch_command) + "\\n" + answer_confirmations()
    lower_result = result.lower()
    if "error" in lower_result or "invalid" in lower_result or "failed" in lower_result:
        log_message("安装补丁 {{0}} 失败. 命令输出: {{1}}".format(patch_filename, result))
        return False

    # 提交补丁，使其正常生效(否则重启后补丁不加载)
    log_message("提交补丁: {{0}}".format(commit_cmd))
    cli_raw(commit_cmd)
    answer_confirmations()

    log_message("补丁 {{0}} 安装并提交成功.".format(patch_filename))

    if reboot_needed:
        log_message("准备重启设备以使补丁生效...")
        cli_raw(REBOOT_CMD_TEMPLATE)
        answer_confirmations(2)
        log_message("重启命令已发送. 脚本将退出.")
        sys.exit(0)
    return True

def download_and_apply_config():
    """下载并应用配置文件"""
    log_message("开始下载配置文件...")
    
    # 下载配置文件
    config_remote_path = CONFIG_DIR + "/" + CONFIG_FILENAME
    config_local_path = "flash:/" + CONFIG_FILENAME
    
    if not download_file(config_remote_path, config_local_path):
        log_message("配置文件下载失败")
        return False

    log_message("配置文件下载成功，开始应用配置...")
    
    # 应用配置（必须带 flash:/ 前缀并显式指定 main）
    apply_config_cmd = "startup saved-configuration flash:/" + CONFIG_FILENAME + " main"
    # 该命令常返回 NULL/空输出，用 cli_raw 吞掉，不做失败判定
    cli_raw(apply_config_cmd)
    
    # 校验 startup 是否已指向目标 cfg（真正判断应用是否成功）
    startup_output = cli_raw("display startup", quiet=True)
    if startup_output and CONFIG_FILENAME.lower() in startup_output.lower():
        log_message("配置文件应用成功")
        return True
    else:
        log_message("配置文件应用失败: display startup 未指向 {{}}".format(CONFIG_FILENAME))
        return False

def main():
    """主函数"""
    log_message("ZTP Python脚本已启动.")
    log_message("目标设备SN: {{DEVICE_SN}}".format(DEVICE_SN=DEVICE_SN))
    log_message("设备型号: {{DEVICE_MODEL}}".format(DEVICE_MODEL=DEVICE_MODEL))

    # 是否需要最终重启：升版本 / 装补丁 / 应用配置 任一发生则最后统一重启一次
    need_reboot = False

    # 验证设备SN
    current_sn = get_device_sn()
    if current_sn and current_sn != DEVICE_SN:
        log_message("警告: 当前设备SN ({{current_sn}}) 与目标SN ({{DEVICE_SN}}) 不匹配".format(current_sn=current_sn, DEVICE_SN=DEVICE_SN))
        # 可以选择继续或退出

    # 检查当前版本
    current_system_version, current_patch_version = get_current_version_info()
    log_message("当前系统版本: {{current_system_version}}".format(current_system_version=current_system_version))
    log_message("当前补丁版本: {{current_patch_version}}".format(current_patch_version=current_patch_version))

    # 归一化比对：文件名(S6800G-CMW710-R8307P10.ipe) 与 发布号(R8307P10) 提取主标记后比较
    target_sys_token = extract_version_token(TARGET_SYSTEM_VERSION)
    cur_sys_token = extract_version_token(current_system_version)
    version_mismatch = bool(UPGRADE_IPE_FILENAME) and bool(cur_sys_token) and cur_sys_token != target_sys_token

    cur_patch_token = extract_version_token(current_patch_version) if current_patch_version else ""
    tgt_patch_token = extract_version_token(UPGRADE_PATCH_FILENAME)
    patch_mismatch = bool(UPGRADE_PATCH_FILENAME) and cur_patch_token != tgt_patch_token

    if version_mismatch:
        # 版本不对：走 boot-loader；若同时配置了补丁，则版本+补丁用一条命令一起做(含 patch 关键字)
        log_message("需要升级系统版本: {{0}} -> {{1}}".format(cur_sys_token, target_sys_token))
        if download_file("version/" + UPGRADE_IPE_FILENAME, "flash:/" + UPGRADE_IPE_FILENAME):
            boot_cmd = UPGRADE_CMD_TEMPLATE.format(ipe=UPGRADE_IPE_FILENAME)
            if patch_mismatch:
                if download_file("version/" + UPGRADE_PATCH_FILENAME, "flash:/" + UPGRADE_PATCH_FILENAME):
                    boot_cmd = UPGRADE_WITH_PATCH_CMD_TEMPLATE.format(ipe=UPGRADE_IPE_FILENAME, patch=UPGRADE_PATCH_FILENAME)
                    log_message("版本与补丁一起升级(单条 boot-loader 命令，含 patch 关键字)")
                else:
                    log_message("补丁文件下载失败，仅升级系统版本")
            if run_boot_loader(boot_cmd, UPGRADE_IPE_FILENAME, False):
                log_message("系统软件已设置为下次启动文件")
                need_reboot = True
        else:
            log_message("升级文件下载失败，跳过系统升级")
    elif patch_mismatch:
        # 版本对、仅补丁不一致：install activate patch + install commit，不碰 boot-loader
        log_message("系统版本已是最新，仅补丁不一致，执行 install activate + commit")
        if download_file("version/" + UPGRADE_PATCH_FILENAME, "flash:/" + UPGRADE_PATCH_FILENAME):
            if install_patch(PATCH_CMD_TEMPLATE, COMMIT_CMD_TEMPLATE, UPGRADE_PATCH_FILENAME, False):
                log_message("补丁已安装并提交")
                need_reboot = True
        else:
            log_message("补丁文件下载失败，跳过补丁安装")
    else:
        log_message("系统版本与补丁均为最新，跳过升级")

    # 下载并应用配置（startup saved-configuration，不 save，不立即重启）
    if CONFIG_FILENAME:
        log_message("开始处理配置文件: {{CONFIG_FILENAME}}".format(CONFIG_FILENAME=CONFIG_FILENAME))
        if download_and_apply_config():
            need_reboot = True

    log_message("ZTP脚本主要步骤执行完成")

    # 统一在最后重启一次：版本/补丁/配置都在重启后生效
    # 注意：全程不调用 save，避免覆盖导入的配置文件
    if need_reboot:
        log_message("准备重启设备以使版本/配置生效...")
        execute_command("reboot force")
        log_message("重启命令已发送，脚本结束.")
        sys.exit(0)

    log_message("无需变更，ZTP脚本执行完成，设备不重启")

if __name__ == "__main__":
    main()
'''
    
    return script_template

def create_unified_script_content(cfg, server_ip="192.168.253.251", config_dir="configuration"):
    """生成「单文件 + SN 字典」统一 ZTP 脚本(替代引导层 + 每设备一份 py)。

    所有设备共用同一份 scripts/ztp_script.py。运行时读取本机 SN 查 DEVICE_CONFIG 字典，
    下载各自 configuration/<config_file> 并应用，同时按决策矩阵处理版本/补丁升级。
    - 只维护 1 个 .py + 每设备 1 个 .cfg，清晰好维护。
    - 保留决策矩阵/型号命令模板/介质前缀/多轮 [Y/N] 应答等全部健壮性。
    """
    devices = cfg.get("devices", {}) or {}
    device_models = cfg.get("device_models", {}) or {}

    def _templatize(cmd, ipe, patch):
        c = cmd or ''
        if ipe and ipe in c:
            c = c.replace(ipe, '{ipe}')
        if patch:
            import re as _re
            c = _re.sub(_re.escape(patch), '{patch}', c, flags=_re.IGNORECASE)
        return c

    # 先生成一份样例，抽取其中已正确转义(单花括号)的辅助函数源码，避免手工重复转义
    sample_dev = None
    sample_mi = {}
    if devices:
        _n, _d = next(iter(devices.items()))
        sample_dev = _d
        sample_mi = device_models.get(_d.get("model", ""), {})
    sample = create_ztp_script_content(
        sample_dev if sample_dev is not None else {"sn": "", "model": ""},
        sample_mi, server_ip, config_dir)
    _s = sample.index("def log_message")
    _e = sample.index("def main()")
    helpers_src = sample[_s:_e]

    entries = []
    for name, dev in devices.items():
        sn = _normalize_field(dev.get("sn", ""))
        if not sn:
            continue
        model = _normalize_field(dev.get("model", ""))
        version_file = _normalize_field(dev.get("version_file", ""))
        patch_file = _normalize_field(dev.get("patch_file", ""))
        mi = device_models.get(model, {})
        ipe = version_file
        patch = patch_file
        target_version = _normalize_field(mi.get("default_version", "")) if ipe else ''
        config_file = dev.get("config_file", "")
        if not config_file:
            config_file = sn + ".cfg"
        else:
            # 防止用户填了文件名但漏写 .cfg 后缀导致下载时找不到文件
            cf = config_file.strip()
            if not cf.lower().endswith(".cfg"):
                cf = cf + ".cfg"
            config_file = cf

        raw_upgrade = mi.get("upgrade_command", "boot-loader file flash:/{ipe} all main")
        raw_patch = mi.get("patch_command", "install activate patch flash:/{patch} all main")
        raw_combined = mi.get("upgrade_with_patch_command", "")
        raw_commit = mi.get("commit_command", "install commit")
        raw_reboot = mi.get("reboot_command", "reboot force")

        upgrade_cmd = _templatize(raw_upgrade, ipe, patch)
        patch_cmd = _templatize(raw_patch, ipe, patch)
        if raw_combined:
            upgrade_with_patch_cmd = _templatize(raw_combined, ipe, patch)
        else:
            import re as _re2
            _m = _re2.search(r'([A-Za-z0-9_]+:/)\{ipe\}', upgrade_cmd)
            _media = _m.group(1) if _m else 'flash:/'
            _patch_seg = 'patch ' + _media + '{patch}'
            derived = upgrade_cmd.replace('{ipe} all main', '{ipe} ' + _patch_seg + ' all main')
            if derived == upgrade_cmd:
                derived = upgrade_cmd.replace('{ipe} main', '{ipe} ' + _patch_seg + ' main')
            upgrade_with_patch_cmd = derived

        entries.append(
            "    {sn}: {{\n"
            "        \"sn\": {snv},\n"
            "        \"model\": {model},\n"
            "        \"target_version\": {tv},\n"
            "        \"ipe\": {ipe},\n"
            "        \"patch\": {patch},\n"
            "        \"config_file\": {cf},\n"
            "        \"upgrade_cmd\": {uc},\n"
            "        \"upgrade_with_patch_cmd\": {uwp},\n"
            "        \"patch_cmd\": {pc},\n"
            "        \"commit_cmd\": {cc},\n"
            "        \"reboot_cmd\": {rc}\n"
            "    }},"
            .format(
                sn=repr(sn), snv=repr(sn), model=repr(model), tv=repr(target_version),
                ipe=repr(ipe), patch=repr(patch), cf=repr(config_file),
                uc=repr(upgrade_cmd), uwp=repr(upgrade_with_patch_cmd),
                pc=repr(patch_cmd), cc=repr(raw_commit), rc=repr(raw_reboot))
        )

    device_config_dict = "{\n" + "\n".join(entries) + "\n}"

    header = (
        "# -*- coding: utf-8 -*-\n"
        "\"\"\"\n"
        "ZTP 单文件多设备脚本 (SN 字典分发)\n"
        "生成时间: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "\n"
        "说明: 所有设备共用同一份 scripts/ztp_script.py。运行时读取本机 SN，\n"
        "      查 DEVICE_CONFIG 字典，下载各自 configuration/<config_file> 并应用，\n"
        "      同时按决策矩阵处理版本/补丁升级。\n"
        "\"\"\"\n"
        "import os\n"
        "import re\n"
        "import sys\n"
        "import time\n"
        "import comware\n\n"
        "LOG_PREFIX = \"ZTP_统一脚本_PYTHON: \"\n\n"
        "# --- SN -> 设备配置 字典(由 GUI 按 ztp_config.json 烤入) ---\n"
        "DEVICE_CONFIG = " + device_config_dict + "\n\n"
        "# 服务器配置(由 DHCP option66 决定，烤入脚本)\n"
        "FILE_SERVER_IP = os.getenv(\"ZTP_FILE_SERVER_IP\", \"" + server_ip + "\")\n"
        "FILE_SERVER_PROTOCOL = \"tftp\"\n"
        "CONFIG_DIR = \"" + config_dir + "\"\n"
        "# 运行时会按 SN 查表填好的变量(模块级，供辅助函数读取)\n"
        "DEVICE_SN = \"\"\n"
        "DEVICE_MODEL = \"\"\n"
        "TARGET_SYSTEM_VERSION = \"\"\n"
        "UPGRADE_IPE_FILENAME = \"\"\n"
        "UPGRADE_PATCH_FILENAME = \"\"\n"
        "CONFIG_FILENAME = \"\"\n"
        "UPGRADE_CMD_TEMPLATE = \"\"\n"
        "UPGRADE_WITH_PATCH_CMD_TEMPLATE = \"\"\n"
        "PATCH_CMD_TEMPLATE = \"\"\n"
        "COMMIT_CMD_TEMPLATE = \"\"\n"
        "REBOOT_CMD_TEMPLATE = \"\"\n"
        "# ------------------------------\n\n"
    )

    main_src = (
        "def get_device_model_identifier():\n"
        "    \"\"\"获取设备型号标识符(用于 SN 未命中时的型号兜底匹配)\"\"\"\n"
        "    out = execute_command(\"display version\")\n"
        "    if out:\n"
        "        m = re.search(r\"^\\s*BOARD TYPE\\s*:\\s*(.+?)(?=\\s*$)\", out, re.MULTILINE | re.IGNORECASE)\n"
        "        if m:\n"
        "            return m.group(1).strip()\n"
        "        m = re.search(r\"^\\s*Product Type\\s*:\\s*(.+?)(?=\\s*$)\", out, re.MULTILINE | re.IGNORECASE)\n"
        "        if m:\n"
        "            return m.group(1).strip()\n"
        "    out2 = execute_command(\"display device manuinfo\")\n"
        "    if out2:\n"
        "        m = re.search(r\"^\\s*DEVICE_NAME\\s*:\\s*(.+?)(?=\\s*$)\", out2, re.MULTILINE | re.IGNORECASE)\n"
        "        if m:\n"
        "            return m.group(1).strip()\n"
        "    return None\n\n"
        "def _normalize_cfg(value):\n"
        "    \"\"\"清洗配置字段，防止 pandas/Excel 空值被烤成 'nan' 字符串。\"\"\"\n"
        "    if value is None:\n"
        "        return \"\"\n"
        "    s = str(value).strip()\n"
        "    if s.lower() in (\"nan\", \"none\", \"null\"):\n"
        "        return \"\"\n"
        "    return s\n\n"
        "def apply_device_config(cfg):\n"
        "    \"\"\"把查到的设备配置填到模块级变量，供辅助函数读取\"\"\"\n"
        "    global DEVICE_SN, DEVICE_MODEL, TARGET_SYSTEM_VERSION, UPGRADE_IPE_FILENAME, UPGRADE_PATCH_FILENAME, CONFIG_FILENAME, UPGRADE_CMD_TEMPLATE, UPGRADE_WITH_PATCH_CMD_TEMPLATE, PATCH_CMD_TEMPLATE, COMMIT_CMD_TEMPLATE, REBOOT_CMD_TEMPLATE\n"
        "    DEVICE_SN = _normalize_cfg(cfg.get(\"sn\") or cfg.get(\"device_name\"))\n"
        "    DEVICE_MODEL = _normalize_cfg(cfg.get(\"model\"))\n"
        "    TARGET_SYSTEM_VERSION = _normalize_cfg(cfg.get(\"target_version\"))\n"
        "    UPGRADE_IPE_FILENAME = _normalize_cfg(cfg.get(\"ipe\"))\n"
        "    UPGRADE_PATCH_FILENAME = _normalize_cfg(cfg.get(\"patch\"))\n"
        "    CONFIG_FILENAME = _normalize_cfg(cfg.get(\"config_file\"))\n"
        "    UPGRADE_CMD_TEMPLATE = cfg.get(\"upgrade_cmd\", \"boot-loader file flash:/{ipe} all main\")\n"
        "    UPGRADE_WITH_PATCH_CMD_TEMPLATE = cfg.get(\"upgrade_with_patch_cmd\", \"\")\n"
        "    PATCH_CMD_TEMPLATE = cfg.get(\"patch_cmd\", \"install activate patch flash:/{patch} all main\")\n"
        "    COMMIT_CMD_TEMPLATE = cfg.get(\"commit_cmd\", \"install commit\")\n"
        "    REBOOT_CMD_TEMPLATE = cfg.get(\"reboot_cmd\", \"reboot force\")\n"
        "    log_message(\"已加载设备配置: model=%s, ipe=%s, patch=%s, config=%s\" % (DEVICE_MODEL, UPGRADE_IPE_FILENAME, UPGRADE_PATCH_FILENAME, CONFIG_FILENAME))\n\n"
        "def resolve_device_config():\n"
        "    \"\"\"按本机 SN 查表；SN 未命中时按型号兜底\"\"\"\n"
        "    sn = get_device_sn()\n"
        "    if not sn:\n"
        "        log_message(\"无法获取本机 SN，终止脚本(不应用配置，不重启)\")\n"
        "        return None\n"
        "    log_message(\"本机 SN: \" + sn)\n"
        "    cfg = DEVICE_CONFIG.get(sn)\n"
        "    if cfg is None:\n"
        "        model = get_device_model_identifier()\n"
        "        if model:\n"
        "            for _k, _v in DEVICE_CONFIG.items():\n"
        "                if _v.get(\"model\", \"\").lower() == model.lower():\n"
        "                    log_message(\"SN 未命中，按型号匹配: %s\" % model)\n"
        "                    cfg = _v\n"
        "                    break\n"
        "    if cfg is None:\n"
        "        log_message(\"未找到 SN=%s 对应的设备配置，终止脚本(请在设备管理新增该设备)\" % sn)\n"
        "        return None\n"
        "    return cfg\n\n"
        "def main():\n"
        "    \"\"\"主函数\"\"\"\n"
        "    log_message(\"ZTP 统一脚本已启动.\")\n"
        "    cfg = resolve_device_config()\n"
        "    if cfg is None:\n"
        "        return\n"
        "    apply_device_config(cfg)\n\n"
        "    need_reboot = False\n\n"
        "    # 检查当前版本\n"
        "    current_system_version, current_patch_version = get_current_version_info()\n"
        "    log_message(\"当前系统版本: %s\" % current_system_version)\n"
        "    log_message(\"当前补丁版本: %s\" % current_patch_version)\n\n"
        "    target_sys_token = extract_version_token(TARGET_SYSTEM_VERSION)\n"
        "    cur_sys_token = extract_version_token(current_system_version)\n"
        "    version_mismatch = bool(UPGRADE_IPE_FILENAME) and bool(cur_sys_token) and cur_sys_token != target_sys_token\n\n"
        "    cur_patch_token = extract_version_token(current_patch_version) if current_patch_version else \"\"\n"
        "    tgt_patch_token = extract_version_token(UPGRADE_PATCH_FILENAME)\n"
        "    patch_mismatch = bool(UPGRADE_PATCH_FILENAME) and cur_patch_token != tgt_patch_token\n\n"
        "    if version_mismatch:\n"
        "        log_message(\"需要升级系统版本: %s -> %s\" % (cur_sys_token, target_sys_token))\n"
        "        if download_file(\"version/\" + UPGRADE_IPE_FILENAME, \"flash:/\" + UPGRADE_IPE_FILENAME):\n"
        "            boot_cmd = UPGRADE_CMD_TEMPLATE.format(ipe=UPGRADE_IPE_FILENAME)\n"
        "            if patch_mismatch:\n"
        "                if download_file(\"version/\" + UPGRADE_PATCH_FILENAME, \"flash:/\" + UPGRADE_PATCH_FILENAME):\n"
        "                    boot_cmd = UPGRADE_WITH_PATCH_CMD_TEMPLATE.format(ipe=UPGRADE_IPE_FILENAME, patch=UPGRADE_PATCH_FILENAME)\n"
        "                    log_message(\"版本与补丁一起升级(单条 boot-loader 命令，含 patch 关键字)\")\n"
        "                else:\n"
        "                    log_message(\"补丁文件下载失败，仅升级系统版本\")\n"
        "            if run_boot_loader(boot_cmd, UPGRADE_IPE_FILENAME, False):\n"
        "                log_message(\"系统软件已设置为下次启动文件\")\n"
        "                need_reboot = True\n"
        "        else:\n"
        "            log_message(\"升级文件下载失败，跳过系统升级\")\n"
        "    elif patch_mismatch:\n"
        "        log_message(\"系统版本已是最新，仅补丁不一致，执行 install activate + commit\")\n"
        "        if download_file(\"version/\" + UPGRADE_PATCH_FILENAME, \"flash:/\" + UPGRADE_PATCH_FILENAME):\n"
        "            if install_patch(PATCH_CMD_TEMPLATE, COMMIT_CMD_TEMPLATE, UPGRADE_PATCH_FILENAME, False):\n"
        "                log_message(\"补丁已安装并提交\")\n"
        "                need_reboot = True\n"
        "        else:\n"
        "            log_message(\"补丁文件下载失败，跳过补丁安装\")\n"
        "    else:\n"
        "        log_message(\"系统版本与补丁均为最新，跳过升级\")\n\n"
        "    # 下载并应用配置\n"
        "    if CONFIG_FILENAME:\n"
        "        log_message(\"开始处理配置文件: %s\" % CONFIG_FILENAME)\n"
        "        if download_and_apply_config():\n"
        "            need_reboot = True\n\n"
        "    log_message(\"ZTP脚本主要步骤执行完成\")\n\n"
        "    if need_reboot:\n"
        "        log_message(\"准备重启设备以使版本/配置生效...\")\n"
        "        execute_command(\"reboot force\")\n"
        "        log_message(\"重启命令已发送，脚本结束.\")\n"
        "        sys.exit(0)\n\n"
        "    log_message(\"无需变更，ZTP脚本执行完成，设备不重启\")\n\n"
        "if __name__ == \"__main__\":\n"
        "    main()\n"
    )

    return header + helpers_src + main_src

def create_bootstrap_script(server_ip="192.168.1.10"):
    """生成「通用引导脚本」(SN 分发)。

    所有设备通过 DHCP option67 拿到的是同一份 scripts/ztp_script.py(本文件)。
    运行时它读取本机 SN，再到 TFTP 服务器拉取 scripts/ztp_<SN>.py 并执行，
    从而实现「多台不同配置的设备并发上电、各自拿到自己的脚本」。

    server_ip: TFTP 服务器 IP(即 option66)，所有设备共用，烤进引导脚本。
    """
    tmpl = '''# -*- coding: utf-8 -*-
"""
ZTP 通用引导脚本 (SN 分发)
说明: 本文件由 DHCP option67 统一下发(scripts/ztp_script.py)，所有设备共用。
      运行时读取本机 SN，再到 TFTP 服务器拉取 scripts/ztp_<SN>.py 并执行，
      从而实现「一台设备一套配置」的并发批量开局。
"""
import os
import re
import sys
import comware

TFTP_SERVER_IP = "__TFTP_SERVER_IP__"
LOG_FILE = "flash:/ztp_bootstrap.log"

def log_message(msg):
    try:
        with open(LOG_FILE, "a") as f:
            f.write(str(msg) + "\\n")
    except Exception:
        pass

def execute_cli(command):
    try:
        cli = comware.CLI(command=command, do_print=False)
        lines = cli.get_output()
        return "\\n".join(lines) if lines else ""
    except Exception as e:
        log_message("CLI执行异常(%s): %s" % (command, e))
        return ""

def get_device_sn():
    out = execute_cli("display device manuinfo")
    if out:
        m = re.search(r"DEVICE_SERIAL_NUMBER\\s*:\\s*(\\S+)", out)
        if m:
            return m.group(1)
        for pat in [r"(?:Serial Number|序列号|SN)\\s*[:#]\\s*(\\S+)", r"\\b([A-Z0-9]{15,})\\b"]:
            m2 = re.search(pat, out)
            if m2:
                return m2.group(1)
        log_message("manuinfo 中未找到 SN，原始输出:\\n" + out)
    else:
        log_message("display device manuinfo 无输出")
    return None

def tftp_get(remote, local):
    try:
        t = comware.Transfer("tftp", TFTP_SERVER_IP, remote, local)
        if hasattr(t, "transfer"):
            t.transfer()
        if os.path.isfile(local):
            return True
        chk = execute_cli("dir " + local)
        if chk and "No such file" not in chk and "not found" not in chk.lower():
            return True
        return False
    except Exception as e:
        log_message("下载失败 %s: %s" % (remote, e))
        return False

def read_device_script(local):
    # 优先 open(Comware VFS 支持 flash:/)；失败回退 more 命令读取
    try:
        with open(local, "r") as f:
            return f.read()
    except Exception:
        pass
    try:
        return execute_cli("more " + local)
    except Exception as e:
        log_message("读取设备脚本失败: %s" % e)
        return None

def main():
    log_message("=== ZTP 引导脚本启动 ===")
    sn = get_device_sn()
    if not sn:
        log_message("无法获取本机 SN，终止引导(不应用任何配置，不重启)")
        return
    log_message("本机 SN: " + sn)
    remote = "scripts/ztp_" + sn + ".py"
    local = "flash:/ztp_" + sn + ".py"
    if not tftp_get(remote, local):
        log_message("未找到 SN=%s 对应的脚本 %s，终止引导(请先在设备管理新增该设备并生成脚本)" % (sn, remote))
        return
    log_message("已下载设备脚本: " + local)
    content = read_device_script(local)
    if not content:
        log_message("设备脚本内容为空或读取失败: " + local)
        return
    try:
        ns = {"__name__": "ztp_device", "comware": comware}
        exec(compile(content, local, "exec"), ns)
        fn = ns.get("main")
        if callable(fn):
            fn()
        else:
            log_message("设备脚本缺少 main()，无法执行")
    except SystemExit:
        log_message("设备脚本请求退出(可能已发送重启)")
    except Exception as e:
        log_message("执行设备脚本异常: %s" % e)

if __name__ == "__main__":
    main()
'''
    return tmpl.replace("__TFTP_SERVER_IP__", server_ip)

# 添加到主工具类的方法
def add_ztp_script_methods_to_main_class():
    """
    返回需要添加到主工具类的方法代码
    """
    methods_code = '''
    def create_ztp_script_content(self, device_info, model_info):
        """创建ZTP脚本内容

        ⚠️ 铁律（参见 ztp_integrated_tool.py 顶部 MEMORY）：
        - config_dir 必须用 ZTP_TFTP_CONFIG_SUBDIR（相对名 "configuration"），
          **绝不用 self.config_dir_var**！后者是 GUI 本地绝对路径
          （"E:\\ZTP2\\tftp_root\\dist\\配置文件"），烤进设备脚本后
          - \\t 被 Python 解析为 tab
          - 子目录变中文
          - 设备 RRQ 请求路径变成 "E:\\...\\配置文件/<SN>.cfg"
          - TFTP 服务根在 dist/，绝对路径必报"文件未找到"
        - server_ip 必须走 _get_tftp_server_ip()（option66 → 服务器IP → 兜底），
          **绝不用 self.ip_var**（HTTP 页 IP），否则两层 IP 不一致。
        """
        try:
            from ztp_integrated_tool import ZTP_TFTP_CONFIG_SUBDIR
            config_dir = ZTP_TFTP_CONFIG_SUBDIR
        except Exception:
            config_dir = "configuration"
        try:
            server_ip = self._get_tftp_server_ip()
        except Exception:
            server_ip = "192.168.253.251"

        return create_ztp_script_content(device_info, model_info, server_ip, config_dir)
    
    def update_script_device_list(self):
        """更新脚本生成页面的设备列表"""
        if hasattr(self, 'script_device_combobox'):
            device_names = list(self.devices.keys())
            self.script_device_combobox['values'] = device_names
            if device_names and not self.script_device_var.get():
                self.script_device_var.set(device_names[0])
    
    def save_script(self):
        """保存脚本到文件"""
        if not hasattr(self, 'script_text'):
            return
            
        content = self.script_text.get(1.0, tk.END).strip()
        if not content:
            messagebox.showwarning("警告", "没有脚本内容可保存")
            return
        
        # 获取选中的设备名称作为默认文件名
        selected_device = self.script_device_var.get()
        default_filename = f"ztp_script_{selected_device}.py" if selected_device else "ztp_script.py"
        
        filename = filedialog.asksaveasfilename(
            defaultextension=".py",
            filetypes=[("Python文件", "*.py"), ("所有文件", "*.*")],
            title="保存ZTP脚本文件",
            initialname=default_filename
        )
        
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(content)
                messagebox.showinfo("成功", f"ZTP脚本已保存到: {filename}")
                self.log_message(f"保存ZTP脚本: {filename}")
            except Exception as e:
                messagebox.showerror("错误", f"保存脚本失败: {str(e)}")
                self.log_message(f"保存脚本失败: {str(e)}")
    
    def clear_script(self):
        """清空脚本内容"""
        if hasattr(self, 'script_text'):
            self.script_text.delete(1.0, tk.END)
'''
    return methods_code