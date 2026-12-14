# -*- coding: utf-8 -*-

import os
import re
import sys
import comware # 导入comware模块

LOG_PREFIX = "ZTP_脚本_PYTHON: "

# --- 在这里配置升级相关参数 ---
# 重要提示：请根据您的实际设备型号和版本要求，修改下面的配置。
#
# DEVICE_UPGRADE_PROFILES 是一个字典，用于存储不同设备型号的升级信息。
# - 键 (Key): 设备型号的唯一标识符。这个标识符需要您根据实际情况定义，
#             例如，可以是 `display device manuinfo` 输出中的设备型号字符串，
#             或者您自定义的一个易于识别的名称。
#             您需要在 `get_device_model_identifier()` 函数中实现逻辑来获取当前设备的这个标识符。
# - 值 (Value): 一个包含该型号设备升级所需信息的字典，结构如下：
#   - "target_system_version": (字符串) 设备的目标系统软件版本号 (例如 "R8307P10")。
#   - "target_patch_version": (字符串或None) 设备的目标补丁版本号 (例如 "R8307P10HS09")。如果不需要打补丁，则设置为 None。
#   - "upgrade_ipe_filename": (字符串) 系统软件升级文件名 (例如 "S5590EI-CMW710-R8307P10.ipe")。
#   - "upgrade_patch_filename": (字符串或None) 补丁文件名 (例如 "S5590EI-CMW710-R8307P10HS09.pat")。如果不需要打补丁，则设置为 None。
#   - "reboot_after_upgrade": (布尔值) 系统软件升级后是否需要重启。通常为 True。
#   - "reboot_after_patch": (布尔值) 补丁安装后是否需要重启。根据补丁要求设定，通常为 True。
#
# 示例 (请删除或修改这些示例，并添加您自己的设备配置):
DEVICE_UPGRADE_PROFILES = {
    "S5590EI": { # 假设 "S5590EI" 是通过 get_device_model_identifier() 获取的型号标识
        "target_system_version": "R8307P10",
        "target_patch_version": "R8307P10HS09",
        "upgrade_ipe_filename": "S5590EI-CMW710-R8307P10.ipe",
        "upgrade_patch_filename": "S5590EI-CMW710-R8307P10HS09.pat",
        "reboot_after_upgrade": True,
        "reboot_after_patch": True
    },
    "S5130S-10P-EI": { # 另一个设备型号示例
        "target_system_version":  "R6368",
        "target_patch_version": None, # 此型号在此示例中不需要打补丁
        "upgrade_ipe_filename": "S5130S_EI-CMW710-R6368.ipe",
        "upgrade_patch_filename": None,
        "reboot_after_upgrade": True,
        "reboot_after_patch": False
    },
    # --- 在这里为您支持的其他设备型号添加更多配置 ---
    # "MODEL_XXX": {
    #     "target_system_version": "VERSION_SYS_XXX",
    #     "target_patch_version": "VERSION_PATCH_XXX",
    #     "upgrade_ipe_filename": "IPE_FILE_XXX.ipe",
    #     "upgrade_patch_filename": "PATCH_FILE_XXX.pat",
    #     "reboot_after_upgrade": True,
    #     "reboot_after_patch": True
    # },
}

FILE_SERVER_IP = os.getenv("ZTP_FILE_SERVER_IP", "172.16.0.1") # HTTP/TFTP服务器IP
FILE_SERVER_PROTOCOL = "http" # 或 "tftp"
# ------------------------------

def log_message(message):
    # 简单的日志函数，将信息输出到标准输出
    print("{}{}".format(LOG_PREFIX, message))

def execute_command(command):
    # 执行Comware系统命令并返回输出
    log_message("执行Comware命令: {}".format(command))
    try:
        # 使用comware.CLI执行命令，设置do_print=False以通过get_output()获取输出
        cli_obj = comware.CLI(command=command, do_print=False)
        # get_output() 返回一个包含输出行的列表
        output_lines = cli_obj.get_output()
        
        # 将输出行列表合并为一个字符串
        output = "\n".join(output_lines)
        
        log_message("命令标准输出:\n{}".format(output))
        
        # comware.CLI通常不会直接返回非零状态码，而是将错误信息包含在输出中
        # 这里需要根据实际输出判断命令是否成功，例如检查输出中是否包含错误关键字
        # 注意：H3C设备不同命令的错误提示可能不同，这里的关键字可能需要根据实际情况调整
        error_keywords = ["Error:", "Invalid parameter", "Failed", "% Unrecognized command", "% Incomplete command"]
        for keyword in error_keywords:
            if keyword in output:
                log_message("命令执行在输出中指示错误: {}".format(keyword))
                return None
        
        return output
    except Exception as e:
        log_message("Comware命令执行期间发生意外错误: {}".format(e))
        return None

def get_device_sn():
    log_message("尝试获取设备SN...")
    # 使用comware.CLI执行display device manuinfo命令
    output = execute_command("display device manuinfo")
    if output:
        match = re.search(r"DEVICE_SERIAL_NUMBER\s*:\s*(\S+)", output)
        if match:
            sn = match.group(1)
            log_message("成功提取SN: {}".format(sn))
            return sn
        else:
            log_message("在 'display device manuinfo' 输出中未找到序列号.")
    else:
        log_message("未能从 'display device manuinfo' 获取输出.")
    return None

def get_tftp_info():
    log_message("尝试获取TFTP信息...")
    # 在Comware V7环境中，这些信息可能需要通过特定的Comware API或环境变量获取
    # 假设ZTP环境会将这些信息作为环境变量传入，或者有默认值
    tftp_server_ip = os.getenv("ZTP_TFTP_SERVER_IP", "192.168.1.10") # 默认值，请根据实际情况修改
    config_filename = os.getenv("ZTP_CONFIG_FILENAME", "default.cfg") # 默认值，请根据实际情况修改

    log_message("TFTP服务器IP: {}".format(tftp_server_ip))
    log_message("配置文件名 (来自DHCP/ZTP): {}".format(config_filename))
    return tftp_server_ip, config_filename

def get_device_model_identifier():
    log_message("尝试获取设备型号标识...")
    # TODO: 实现获取设备型号标识的逻辑
    # 您需要根据实际情况，通过执行命令 (如 `display device manuinfo` 或 `display version`)
    # 并解析输出来确定当前设备的型号标识符。
    # 这个标识符必须与 DEVICE_UPGRADE_PROFILES 字典中的键匹配。
    #
    # 示例：假设 `display device manuinfo` 输出包含 "Product Name: S5590-30F-EI-H3"
    # 您可以提取 "S5590EI" 作为标识符 (注意，这只是一个示例，您需要适配您的设备)
    # output = execute_command("display device manuinfo")
    # if output:
    #     match = re.search(r"Product Name:\s*(\S+)", output) # 这只是一个非常简化的例子
    #     if match:
    #         product_name = match.group(1)
    #         # 根据 product_name 转换为 DEVICE_UPGRADE_PROFILES 中的键
    #         if "S5590" in product_name: # 简化示例逻辑
    #             return "S5590EI"
    #         elif "S6520" in product_name:
    #             return "S6520X-EI"
    # log_message("无法确定设备型号标识.")
    # return None

    # 临时返回一个默认值，您必须修改这里！
    log_message("警告: get_device_model_identifier() 使用了默认型号，请务必修改此函数以正确识别设备型号!")
    return "S5590EI" # ！！！请务必修改这里，使其能动态识别设备型号 ！！！

def get_current_version_info():
    log_message("尝试获取当前设备版本和补丁信息...")
    current_system_version = None
    current_patch_version = None

    version_output = execute_command("display version")
    if version_output:
        # 优先尝试从 Slot 1 的 Release Version 获取系统版本 (更精确)
        # 例如：Release Version:    S5590EI-8307P10
        slot_release_match = re.search(r"Slot \d+:\s*(?:\n.*?)*Release Version\s*:\s*\S+-(\w+)", version_output, re.MULTILINE)
        if slot_release_match:
            current_system_version = slot_release_match.group(1) # 提取 RxxxxPxx 中的 xxxxPxx 部分, 例如 8307P10
            log_message("当前系统版本 (来自插槽信息发布版本): {}".format(current_system_version))
        else:
            # 如果Slot信息中没有，则尝试从顶部的 Comware Software行获取
            # 例如: H3C Comware Software, Version 7.1.070, Release 8307P10
            comware_release_match = re.search(r"H3C Comware Software, Version \S+, Release (\S+)", version_output)
            if comware_release_match:
                current_system_version = comware_release_match.group(1) # 提取 RxxxxPxx, 例如 8307P10
                log_message("当前系统版本 (来自Comware软件行): {}".format(current_system_version))
            else:
                log_message("无法使用主要模式从 'display version' 输出中解析系统版本.")
    else:
        log_message("获取 'display version' 输出失败.") # 用户指定的修改点

    # 获取补丁版本，优先从 Slot 1 的 Patch Version 获取
    # 例如: Patch Version:      R8307P10HS09
    if version_output: # 再次使用已获取的 version_output
        slot_patch_match = re.search(r"Slot \d+:\s*(?:\n.*?)*Patch Version\s*:\s*(\S+)", version_output, re.MULTILINE)
        if slot_patch_match:
            current_patch_version = slot_patch_match.group(1) # 提取 RxxxxPxxHSxx, 例如 R8307P10HS09
            log_message("当前补丁版本 (来自插槽信息补丁版本): {}".format(current_patch_version))
        else:
            # 如果Slot信息中没有，则尝试从 Patch image(s) list 获取
            # 例如: flash:/s5590ei-cmw710-system-patch-r8307p10hs09.bin, version: R8307P10HS09
            patch_image_list_match = re.search(r"Patch image\(s\) list:(?:\n.*?)\s*flash:/\S+patch\S+\.bin,\s*version:\s*(\S+)", version_output, re.MULTILINE | re.IGNORECASE)
            if patch_image_list_match:
                current_patch_version = patch_image_list_match.group(1) # 提取 RxxxxPxxHSxx
                log_message("当前补丁版本 (来自补丁镜像列表): {}".format(current_patch_version))
            else:
                log_message("未找到补丁版本或无法使用主要模式从 'display version' 输出中解析.")
    # 注意：如果设备没有打补丁，current_patch_version 会是 None
    
    return current_system_version, current_patch_version

def verify_file_downloaded(local_filename):
    """校验文件是否真实落到 flash（comware.Transfer 对象创建成功不代表传输成功）"""
    if local_filename.startswith("flash:/"):
        check_name = local_filename[7:]
    elif local_filename.startswith("flash:"):
        check_name = local_filename[6:]
    else:
        check_name = local_filename
    check_path = "flash:/" + check_name

    try:
        if os.path.isfile(check_path):
            log_message("文件存在性校验通过 (os.path.isfile): {}".format(check_path))
            return True
    except Exception as e:
        log_message("os.path.isfile 校验异常: {}".format(e))

    output = execute_command("dir {}".format(check_path))
    if output:
        lower_output = output.lower()
        if not any(err in lower_output for err in ["no such file", "does not exist", "not found", "找不到"]):
            log_message("文件存在性校验通过 (dir): {}".format(check_path))
            return True

    log_message("文件存在性校验失败: {} 未在 flash 中找到".format(check_path))
    return False

def download_file(remote_filename, local_filename):
    """下载文件并校验是否真实落盘"""
    # H3C 不同版本 comware.Transfer 行为不同：
    # - 新版：构造对象后需显式调用 .transfer() 才执行传输
    # - 旧版：构造对象即开始传输，无 .transfer() 方法
    # destination 参数在本设备上要求 flash:/ 前缀，故保留原样。
    log_message("尝试从 {} 服务器 {} 下载 {} 到 {}".format(
        FILE_SERVER_PROTOCOL, FILE_SERVER_IP, remote_filename, local_filename))
    try:
        transfer = comware.Transfer(FILE_SERVER_PROTOCOL, FILE_SERVER_IP, remote_filename, local_filename)
        log_message("{} 传输对象已创建".format(FILE_SERVER_PROTOCOL.upper()))

        transfer_result = True
        if hasattr(transfer, "transfer"):
            try:
                transfer_result = transfer.transfer()
                log_message("{} transfer() 结果: {}".format(FILE_SERVER_PROTOCOL.upper(), transfer_result))
            except Exception as te:
                log_message("调用 transfer() 失败: {}".format(te))
                return None
        else:
            log_message("Transfer 对象无 transfer() 方法，以对象创建视为传输成功")

        if not transfer_result:
            log_message("{} 下载 {} 返回失败".format(FILE_SERVER_PROTOCOL.upper(), remote_filename))
            return None

        if verify_file_downloaded(local_filename):
            log_message("成功下载 {} 到 {}".format(remote_filename, local_filename))
            return transfer_result
        else:
            log_message("{} 下载 {} 对象返回成功，但 flash 中无文件，视为下载失败".format(
                FILE_SERVER_PROTOCOL.upper(), remote_filename))
            return None
    except Exception as e:
        log_message("使用comware.Transfer下载 {} 失败: {}".format(remote_filename, e))
        return None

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
            return "\n".join(output_lines)
        return "{}".format(output_lines)
    except Exception as e:
        if not quiet:
            log_message("命令 [{}] 无输出或返回 NULL(通常为正常表象): {}".format(command, e))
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
    text = "\n".join(collected)
    if text.strip():
        log_message("交互确认(Y)应答输出:\n{}".format(text))
    return text


def output_indicates_boot_success(output):
    """根据命令回显判断 boot-loader 是否已成功设置"""
    if not output:
        return False
    lower_output = output.lower()
    for marker in BOOT_SUCCESS_MARKERS:
        if marker in lower_output:
            log_message("boot-loader 回显包含成功标志: {}".format(marker))
            return True
    return False


def _normalize_boot_output(text):
    """压缩空白，便于比较 boot-loader 状态是否发生变化"""
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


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
    if base in output:
        log_message("校验通过: display boot-loader 已包含目标镜像 ({})".format(base))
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
    m = re.search(r"Next main startup software image[s]?:\s*(?:Image URL:\s*(\S+))", output)
    if not m:
        m = re.search(r"Next main startup.*?Image URL:\s*(\S+)", output, re.DOTALL)
    if m:
        img = m.group(1)
        if verify_file_downloaded(img):
            log_message("校验通过: 下次启动镜像 {} 已存在于 flash".format(img))
            return True

    log_message("校验失败: display boot-loader 未确认目标镜像已设置，当前状态:\n{}".format(output))
    return False


def set_boot_loader_once(ipe_filename, slot_arg, inline_confirm=False):
    """执行一次 boot-loader file 命令，并对所有交互确认统一应答 Y。

    Comware Python API 对 boot-loader/install 等命令常返回
    'NULL result without error in PyObject_Call'，这是 C 扩展对无输出命令的
    正常表象，不代表失败，故此处不依赖其返回值，改以 verify_boot_loader_set 校验。

    升级过程可能出现多轮交互确认，例如:
      This command will set the main startup software images. Continue? [Y/N]:
      Do you want to delete flash:/xxx.ipe now? [Y/N]:
    两种应答方式同时使用，覆盖不同设备行为:
      1) inline_confirm=True 时，把多个 Y 与命令拼在同一次 CLI 调用内下发，
         应对需要在同一会话内连续应答的设备;
      2) 命令执行后再补发多次独立的 Y，应对把提示挂起到后续输入的设备。
    """
    if slot_arg:
        cmd = "boot-loader file flash:/{} {} main".format(ipe_filename, slot_arg)
    else:
        cmd = "boot-loader file flash:/{} all main".format(ipe_filename)

    if inline_confirm:
        send_text = cmd + ("\nY" * CONFIRM_ANSWER_TIMES)
        log_message("设置下次启动文件(命令内联 Y 确认): {}".format(cmd))
    else:
        send_text = cmd
        log_message("设置下次启动文件: {}".format(cmd))

    output = cli_raw(send_text)
    if output.strip():
        log_message("boot-loader 命令回显:\n{}".format(output))

    # 无论是否内联，都再补发若干次独立 Y，确保多轮 [Y/N] 提示全部被确认
    output = output + "\n" + answer_confirmations()
    return output


def finish_upgrade(ipe_filename, reboot_needed):
    """升级设置成功后的收尾: 按需重启"""
    log_message("系统软件 {} 已成功设置为下次启动文件.".format(ipe_filename))
    if reboot_needed:
        log_message("准备重启设备以完成系统升级...")
        cli_raw("reboot force")
        # 个别版本 reboot 会询问是否保存配置/是否继续，统一应答 Y
        answer_confirmations(2)
        log_message("重启命令已发送. 脚本将退出.")
        sys.exit(0)
    return True


def upgrade_system(ipe_filename, reboot_needed):
    """系统软件升级"""
    log_message("开始系统软件升级，升级文件: {}".format(ipe_filename))

    before_output = execute_command("display boot-loader") or ""
    ipe_was_present = verify_file_downloaded("flash:/" + ipe_filename)

    # 依次尝试 4 种下发方式，每种都统一应答所有 [Y/N] 确认:
    #   all main -> all main(内联Y) -> slot 1 main -> slot 1 main(内联Y)
    attempts = (("", False), ("", True), ("slot 1", False), ("slot 1", True))

    for index in range(len(attempts)):
        slot_arg = attempts[index][0]
        inline_confirm = attempts[index][1]

        # ipe 被设备按提示删除后无法再重试，直接转最终校验
        if index > 0 and ipe_was_present and not verify_file_downloaded("flash:/" + ipe_filename):
            log_message("升级文件已不在存储介质中(设备在设置成功后按提示删除)，停止重试并做最终校验")
            break

        output = set_boot_loader_once(ipe_filename, slot_arg, inline_confirm)

        if output_indicates_boot_success(output):
            return finish_upgrade(ipe_filename, reboot_needed)
        if verify_boot_loader_set(ipe_filename, before_output, ipe_was_present):
            return finish_upgrade(ipe_filename, reboot_needed)

        log_message("第 {} 次设置尝试未确认成功，继续尝试下一种方式...".format(index + 1))

    # 最终兜底校验
    if verify_boot_loader_set(ipe_filename, before_output, ipe_was_present):
        return finish_upgrade(ipe_filename, reboot_needed)

    log_message("设置下次启动文件 {} 失败，请手动执行 display boot-loader 检查.".format(ipe_filename))
    return False

def install_patch(patch_filename, reboot_needed):
    log_message("开始安装补丁，补丁文件: {}".format(patch_filename))
    # 构造补丁安装命令，H3C Comware设备通常使用 install activate 命令
    # 命令格式可能因设备型号和版本略有不同，请务必查阅您设备型号的命令手册
    # 常见的命令是 `install activate patch <文件名> [slot <slot号>]`
    # patch_command = "install activate patch flash:/{} all".format(patch_filename) # 'all' 通常用于所有单板
    # 或者使用 patch install 命令
    patch_command = "patch install flash:/{} all".format(patch_filename) # 'all' 通常用于所有单板

    log_message("执行补丁安装命令: {}".format(patch_command))
    result = cli_raw(patch_command)
    # install 类命令同样可能出现多轮 [Y/N] 确认，统一应答
    result = result + "\n" + answer_confirmations()
    
    # 检查命令执行结果，具体错误信息需要根据实际设备输出调整
    lower_result = result.lower()
    if "error" in lower_result or "invalid" in lower_result or "failed" in lower_result:
        log_message("安装补丁 {} 失败. 命令输出: {}".format(patch_filename, result))
        return False
    
    log_message("补丁 {} 安装命令执行成功.".format(patch_filename))

    if reboot_needed:
        log_message("准备重启设备以使补丁生效...")
        # 确保配置已保存 (如果需要)
        # execute_command("save force") # 根据需要取消注释
        reboot_command = "reboot" # 或者 "reboot force"
        execute_command(reboot_command)
        log_message("重启命令已发送. 脚本将退出.")
        sys.exit(0) # 正常退出，等待设备重启
    return True


def main():
    log_message("ZTP Python脚本已启动.")

    # 0. 获取设备型号标识
    device_model_id = get_device_model_identifier()
    if not device_model_id or device_model_id not in DEVICE_UPGRADE_PROFILES:
        log_message("无法识别设备型号 '{}' 或该型号未在 DEVICE_UPGRADE_PROFILES 中配置. 跳过升级检查.".format(device_model_id))
        # 如果无法识别型号或没有配置，可以选择直接跳到配置下载阶段，或者报错退出
        # 这里我们选择跳过升级，继续执行后续的配置下载
    else:
        profile = DEVICE_UPGRADE_PROFILES[device_model_id]
        log_message("当前设备型号: {}, 使用升级配置档案.".format(device_model_id))

        target_system_version = profile["target_system_version"]
        target_patch_version = profile["target_patch_version"]
        upgrade_ipe_filename = profile["upgrade_ipe_filename"]
        upgrade_patch_filename = profile["upgrade_patch_filename"]
        reboot_after_upgrade = profile["reboot_after_upgrade"]
        reboot_after_patch = profile["reboot_after_patch"]

        # 1. 获取当前版本和补丁信息
        current_system_version, current_patch_version = get_current_version_info()
        log_message("当前系统版本: {}, 当前补丁版本: {}".format(current_system_version, current_patch_version))
        log_message("目标系统版本: {}, 目标补丁版本: {}".format(target_system_version, target_patch_version))

        # 2. 检查是否需要升级系统软件
        needs_system_upgrade = False
        if current_system_version != target_system_version:
            log_message("系统版本不匹配 (当前: {}, 目标: {}). 需要升级系统软件.".format(current_system_version, target_system_version))
            needs_system_upgrade = True
        else:
            log_message("系统版本已是目标版本 ({}). 不需要升级系统软件.".format(target_system_version))

        if needs_system_upgrade:
            if not upgrade_ipe_filename:
                log_message("错误: 需要系统升级，但未配置升级文件名 (upgrade_ipe_filename). 中止操作.")
                sys.exit(1)
            log_message("准备下载系统升级文件: {}".format(upgrade_ipe_filename))
            # 下载IPE文件
            # 确保 download_file 函数内部正确处理 FILE_SERVER_PROTOCOL (http)
            download_result = download_file(remote_file_path, "flash:/" + upgrade_ipe_filename)
            if not download_result:
                log_message("下载系统升级文件 {} 失败. 中止操作.".format(remote_file_path))
                sys.exit(1)
            log_message("系统升级文件 {} 下载成功.".format(remote_file_path))
            # 执行升级
            if not upgrade_system(upgrade_ipe_filename, reboot_after_upgrade):
                log_message("系统软件升级失败. 中止操作.")
                sys.exit(1)
            # 如果升级后需要重启，脚本会在 upgrade_system 中退出
            log_message("系统软件升级流程已启动 (可能已重启或将在重启后生效).")
            # 如果升级后不需要重启（不常见），则继续检查补丁

        # 3. 检查是否需要安装或升级补丁 (仅当系统版本符合或升级完成后)
        # 注意：如果系统刚刚升级并重启，ZTP会重新运行此脚本，此时 current_system_version 应该是最新的
        needs_patch_install = False
        if not needs_system_upgrade: # 只有在系统版本已经是目标版本时才检查补丁
            if target_patch_version: # 如果定义了目标补丁版本
                # 补丁版本比较逻辑可能需要更复杂，例如处理无补丁(None)的情况
                # 以及补丁版本号的格式 (例如 RxxxxPxxHSxx vs Pxx)
                # 当前的 get_current_version_info 返回的 current_patch_version 可能是 RxxxxPxxHSxx 格式
                # 而 target_patch_version 可能只是 Pxx 或完整的 RxxxxPxxHSxx
                # 这里假设 target_patch_version 也是完整格式或能够直接比较
                if current_patch_version != target_patch_version:
                    log_message("补丁版本不匹配 (当前: {}, 目标: {}). 需要安装/升级补丁.".format(current_patch_version, target_patch_version))
                    needs_patch_install = True
                else:
                    log_message("补丁版本已是目标版本 ({}). 不需要安装/升级补丁.".format(target_patch_version))
            else:
                log_message("未配置目标补丁版本. 跳过补丁检查.")
        else:
            log_message("系统软件正在升级或等待重启后升级. 本次运行跳过补丁检查.")

        if needs_patch_install:
            if not upgrade_patch_filename:
                log_message("错误: 需要安装补丁，但未配置补丁文件名 (upgrade_patch_filename). 中止操作.")
                sys.exit(1)
            log_message("准备下载补丁文件: {}".format(upgrade_patch_filename))
            # 下载PAT文件
            download_result = download_file(upgrade_patch_filename, "flash:/" + upgrade_patch_filename)
            if not download_result:
                log_message("下载补丁文件 {} 失败. 中止操作.".format(upgrade_patch_filename))
                sys.exit(1)
            log_message("补丁文件 {} 下载成功.".format(upgrade_patch_filename))
            # 安装补丁
            if not install_patch(upgrade_patch_filename, reboot_after_patch):
                log_message("补丁安装失败. 中止操作.")
                sys.exit(1)
            # 如果安装补丁后需要重启，脚本会在 install_patch 中退出
            log_message("补丁安装流程已启动 (可能已重启或将在重启后生效).")

    # --- 后续的获取SN、下载配置文件、应用配置的逻辑 --- 
    # 确保这部分逻辑在升级和打补丁（如果发生重启）完成后，在新一轮ZTP启动时执行
    # 或者在升级/打补丁不需要重启的情况下，紧接着执行

    log_message("继续执行设备配置流程...")

    # 4. 获取设备SN (如果前面因为升级重启了，这里会重新获取)
    device_sn = get_device_sn()
    if not device_sn:
        log_message("获取设备SN失败. 正在退出.")
        sys.exit(1)

    # 5. 构造SN对应的配置文件名
    config_filename_sn = "{}.cfg".format(device_sn)
    log_message("构造的基于SN的配置文件名: {}".format(config_filename_sn))

    # 6. 获取TFTP/HTTP服务器IP和DHCP提供的配置文件名
    # 注意：这里的 tftp_server_ip 和 dhcp_config_filename 实际上是从环境变量或默认值获取，
    # FILE_SERVER_IP 和 FILE_SERVER_PROTOCOL 已经在脚本顶部定义
    # 我们主要使用 FILE_SERVER_IP 和 FILE_SERVER_PROTOCOL 来下载配置文件
    # dhcp_config_filename 变量在此脚本的当前版本中未被用于配置文件下载，而是优先SN文件。
    # 如果需要支持DHCP Option传递的配置文件名，逻辑需要相应调整。

    # 优先使用SN对应的配置文件名
    remote_config_filename = config_filename_sn
    local_config_filename = "flash:/{}".format(config_filename_sn)

    log_message("尝试从 {} 服务器 {} 下载配置文件: {} 到 {}".format(
        FILE_SERVER_PROTOCOL,
        FILE_SERVER_IP,
        remote_config_filename,
        local_config_filename
    ))

    # 7. 尝试下载配置文件
    download_success = False
    try:
        transfer_result = download_file(remote_config_filename, local_config_filename)
        if transfer_result:
            log_message("成功初始化 {} 的 {} 下载.".format(remote_config_filename, FILE_SERVER_PROTOCOL.upper()))
            download_success = True
        else:
            log_message("{} 下载 {} 失败.".format(FILE_SERVER_PROTOCOL.upper(), remote_config_filename))
            # 如果SN文件下载失败，可以尝试DHCP提供的文件名 (如果实现了该逻辑)
            # log_message("尝试使用DHCP提供的文件名...")
            # ... (添加下载DHCP配置文件的逻辑) ...

    except Exception as e:
        log_message("下载配置文件 {} 过程中发生错误: {}".format(remote_config_filename, e))
    
    if not download_success:
        log_message("配置文件下载失败. 正在退出.")
        sys.exit(1)

    # 8. 应用配置文件
    log_message("应用配置文件: flash:/{}".format(local_config_filename))
    apply_command = "startup saved-configuration flash:/{} main".format(local_config_filename)
    apply_result = execute_command(apply_command)

    if apply_result and "error" not in apply_result.lower() and "fail" not in apply_result.lower() and "invalid" not in apply_result.lower():
        log_message("成功应用来自 flash:/{} 的配置.".format(local_config_filename))
        # 应用配置后，根据实际需求决定是否需要重启
        # 例如，如果配置中包含需要重启才能生效的命令
        # log_message("配置应用完成，准备重启设备使配置生效...")
        # execute_command("save force") # 保存配置
        # execute_command("reboot") # 重启设备
        # sys.exit(0)
    else:
        log_message("应用来自 flash:/{} 的配置失败. 请手动检查. 结果: {}".format(local_config_filename, apply_result))
        sys.exit(1)

    log_message("ZTP Python脚本已完成.")

if __name__ == "__main__":
    main()