"""打开学习书桌：确保同一学习库的书桌服务在运行，并用默认浏览器打开首页。

    study-desk [学习库目录] [--no-browser] [--host <ip> | --lan]

不给目录时用当前目录（或它上面最近的学习库）。同一学习库已有服务（例如某个 Claude 会话在托管）
就直接复用；否则在本进程内启动，进程存活期间服务可用，关闭窗口或按 Ctrl+C 即停止。
"""

from __future__ import annotations

import argparse
import socket
import sys
import time
import webbrowser
from pathlib import Path

from . import context, paths, viewer_http

_PAIRING = "iPad 上第一次用侧边栏里的 Claude 要配对一次：在这台电脑的侧边栏点「⋯」→「设备」→「配对新设备」。"


def listening(port: int, host: str = "127.0.0.1") -> bool:
    target = "127.0.0.1" if host in {"0.0.0.0", "::", "*"} else host
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((target, port)) == 0


def vault_root(given: str | None) -> Path:
    """The vault to open: the given directory, else the nearest one around the current directory."""
    if given is None:
        found = paths.find_root(Path.cwd())
        if found is None:
            raise ValueError("当前目录不是学习库。进入学习库目录再运行，或者把学习库路径写在命令后面："
                             "study-desk <学习库目录>。还没有学习库的话，先在一个空文件夹里开 Claude Code，"
                             "说「建一个学习库」或用 /study:course-init。")
        return found
    root = paths.to_native(given).resolve()
    if not root.is_dir():
        raise ValueError(f"目录不存在：{root}")
    if not (root / paths.STUDY_DIRNAME).is_dir():
        raise ValueError(f"{root} 还不是学习库（里面没有 .study 目录）。先在这个文件夹里开 Claude Code，"
                         "说「建一个学习库」或用 /study:course-init。")
    return root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="study-desk", description=__doc__.splitlines()[0])
    parser.add_argument("vault", nargs="?", help="学习库根目录（默认：当前目录所在的学习库）")
    parser.add_argument("--no-browser", action="store_true", help="只启动服务，不打开浏览器")
    parser.add_argument("--host", help="监听地址（如 127.0.0.1、0.0.0.0 或局域网 IP；默认读取 vault.yaml viewer.host）")
    parser.add_argument("--lan", action="store_true", help="等同于 --host 0.0.0.0，开放局域网 / iPad 访问")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace", line_buffering=True)

    host = "0.0.0.0" if args.lan else args.host
    try:
        study = context.open_root(vault_root(args.vault))
        effective_host = host if host is not None else study.viewer_host()
        reused = listening(study.viewer_port(), effective_host)
        url = viewer_http.ensure_viewer(study, host=host) + "/"
        lan_urls = viewer_http.viewer_lan_urls(study, host=host)
    except Exception as exc:
        print(f"学习书桌没能启动：{exc}")
        return 1

    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW("学习书桌（关闭此窗口即停止服务）")
    opened = not args.no_browser and webbrowser.open(url)
    opened_note = "浏览器已打开。" if opened else "未自动打开浏览器，请手动打开上面的地址。"

    if reused:
        print(f"学习书桌已在运行：{url}")
        if lan_urls:
            print("局域网 / iPad 访问地址：" + "  ".join(lan_urls))
            print(_PAIRING)
        print(f"{opened_note}该服务由另一个窗口或某个 Claude 会话开着；若是会话开的，会话结束后它会停，到时再打开一次即可。")
        time.sleep(3)
        return 0

    print(f"学习书桌已启动：{url}")
    if lan_urls:
        print("局域网 / iPad 访问地址：" + "  ".join(lan_urls))
        print(_PAIRING)
    print(f"{opened_note}选课程、点单元，就能重看讲义、翻原书、做题；点「检查」后作答当场保存。")
    print("讲义末尾的「继续」或右下角的「问 Claude」会让 Claude 接着讲，它会先看你交的作答。")
    print()
    print("用完后关闭这个窗口或按 Ctrl+C 即可停止服务（只关浏览器标签页不会停，也没有影响）。")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
