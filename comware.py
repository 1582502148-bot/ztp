# Fake comware module for local testing
class CLI:
    def __init__(self, command=None, verbose=False, do_print=True):
        print("[FAKE COMWare] CLI initialized")
        self.verbose = verbose
        self.do_print = do_print
        self.command = command
        self.output_lines = []
        
        # 如果提供了命令，立即执行
        if command:
            self._execute_command(command)
    
    def _execute_command(self, cmd):
        print(f"[FAKE COMWare] Executing command: {cmd}")
        # 模拟基于命令的输出
        if "display version" in cmd:
            output = "Comware Software, Version 7.1.075, Release 8307P10\nCopyright (c) 2004-2023 New H3C Technologies Co., Ltd. All rights reserved.\nH3C S5130S-28S-EI uptime is 0 week, 0 day, 0 hour, 2 minutes\nPatch Version: R8307P10HS09"
        elif "display device manuinfo" in cmd:
            output = "DEVICE_NAME                 : S5130S-28S-EI\nDEVICE_SERIAL_NUMBER        : 210235A3J6H208000040\nMAC_ADDRESS                 : 00-11-22-33-44-55"
        elif "startup saved-configuration" in cmd:
            output = "Please wait...\nConfiguration file flash:/210235A3J6H208000040.cfg will be used as the main startup configuration file at the next reboot.\nDone."
        elif "save" in cmd:
            output = "The current configuration will be written to the device. Are you sure? [Y/N]:Y\nPlease wait...\nConfiguration is saved to device successfully."
        elif "reboot" in cmd:
            output = "Reboot device? [Y/N]:Y\nThis command will reboot the device. Continue? [Y/N]:Y\nNow rebooting, please wait..."
        else:
            output = "[FAKE COMWare] Command executed successfully."
        
        self.output_lines = output.split('\n')
        
        if self.do_print:
            print(output)
    
    def get_output(self):
        """返回命令输出行的列表"""
        return self.output_lines

    def exec_cmd(self, cmd, timeout=60):
        """兼容旧的API"""
        self._execute_command(cmd)
        return '\n'.join(self.output_lines)

class ConFile:
    def __init__(self, verbose=False):
        print("[FAKE COMWare] ConFile initialized")
        self.verbose = verbose

    def tftp_get(self, remote_ip, remote_file, local_file, timeout=300):
        print(f"[FAKE COMWare] TFTP GET: remote_ip={remote_ip}, remote_file={remote_file}, local_file={local_file}")
        # Simulate successful download by creating an empty local file
        try:
            with open(local_file, 'w') as f:
                f.write("fake content")
            return True
        except Exception as e:
            print(f"[FAKE COMWare] Error creating fake file: {e}")
            return False

class Transfer:
    def __init__(self, protocol, server_ip, remote_file, local_file, user='', password=''):
        print(f"[FAKE COMWare] Transfer initialized: {protocol}://{server_ip}/{remote_file} -> {local_file}")
        self.protocol = protocol
        self.server_ip = server_ip
        self.remote_file = remote_file
        self.local_file = local_file
        self.user = user
        self.password = password
        
        # 模拟文件传输成功
        print(f"[FAKE COMWare] Simulating {protocol.upper()} transfer...")
        try:
            # 创建一个模拟的本地文件
            import os
            os.makedirs(os.path.dirname(local_file) if os.path.dirname(local_file) else '.', exist_ok=True)
            with open(local_file, 'w') as f:
                f.write(f"# Fake content for {remote_file}\n# Downloaded via {protocol} from {server_ip}\n")
            print(f"[FAKE COMWare] Transfer completed successfully")
        except Exception as e:
            print(f"[FAKE COMWare] Transfer failed: {e}")
            raise e

def get_product_series():
    print("[FAKE COMWare] get_product_series called")
    return "S5130S"

def get_product_model():
    print("[FAKE COMWare] get_product_model called")
    return "S5130S-28S-EI"

# Add other functions/classes from comware module as needed for testing