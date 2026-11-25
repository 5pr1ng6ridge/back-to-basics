"""Serve the lesson viewer for a vault without an MCP session (previews, debugging).

    uv run --directory harness/server python ../scripts/serve_viewer.py <vault> [--host <ip> | --lan]
"""

import argparse
import sys
import time

from study_harness import context, viewer_http


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("vault", help="学习库根目录")
    parser.add_argument("--host", help="监听地址（如 127.0.0.1、0.0.0.0 或局域网 IP；默认读取 vault.yaml viewer.host）")
    parser.add_argument("--lan", action="store_true", help="等同于 --host 0.0.0.0，开放局域网 / iPad 访问")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace", line_buffering=True)

    host = "0.0.0.0" if args.lan else args.host
    study = context.open_root(args.vault)
    base = viewer_http.ensure_viewer(study, host=host)
    print(base, flush=True)
    for lan_url in viewer_http.viewer_lan_urls(study, host=host):
        print(f"LAN: {lan_url}", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    sys.exit(main())
