"""课后入口：确保学习书桌在运行，并用默认浏览器打开首页。

    python -I open_viewer.py <vault> [--no-browser] [--host <ip> | --lan]

和安装后的 `study-desk` 命令相同；保留给直接用服务器虚拟环境启动的包装脚本。
"""

import sys

from study_harness.desk_cli import main

if __name__ == "__main__":
    sys.exit(main())
