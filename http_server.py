import http.server
import socketserver
import os

# 设置HTTP服务器监听的端口
PORT = 80

# 设置服务器根目录为 tftp_root 目录
# TFTP_ROOT_PARENT = os.path.dirname(os.path.abspath(__file__)) # 这是 tftp_root 目录
# WEB_ROOT = os.path.join(TFTP_ROOT_PARENT, 'scripts') # 这是旧的，服务 scripts 子目录

WEB_ROOT = os.path.dirname(os.path.abspath(__file__))  # 正确的：服务整个 tftp_root 目录

# 确保WEB_ROOT存在 (实际上如果脚本就在tftp_root下，这个检查不是必须的，但保留也无妨)
if not os.path.exists(WEB_ROOT):
    # 这个分支理论上不应该进入，因为 __file__ 所在的目录必然存在
    print(f"Error: Web root directory {WEB_ROOT} does not exist.")
    exit(1)

os.chdir(WEB_ROOT) # 切换到正确的 WEB_ROOT

Handler = http.server.SimpleHTTPRequestHandler

with socketserver.TCPServer(("", PORT), Handler) as httpd:
    print(f"Serving HTTP on port {PORT} from directory: {WEB_ROOT}")
    # 动态获取本机IP地址用于提示，或者继续使用硬编码的IP
    # import socket
    # hostname = socket.gethostname()
    # local_ip = socket.gethostbyname(hostname) 
    # print(f"You can access files via http://{local_ip}:{PORT}/")
    print(f"You can access files via http://192.168.1.10:{PORT}/") # 假设192.168.1.10是正确的IP
    httpd.serve_forever()
# WEB_ROOT = os.path.join(os.path.dirname(__file__), 'scripts') # 旧的配置
WEB_ROOT = os.path.dirname(__file__)  # 服务整个 tftp_root 目录