"""启动入口:python run.py [--host 0.0.0.0] [--port 8001] [--open]

等价于 uvicorn app.main:app
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser

import uvicorn

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))


def main() -> None:
    parser = argparse.ArgumentParser(description="MySQL 分库跨库检索工具")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址(默认 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8001, help="监听端口(默认 8001)")
    parser.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    parser.add_argument("--reload", action="store_true", help="开发模式:代码变更自动重载")
    args = parser.parse_args()

    # 确保以项目根目录为工作目录,便于定位 static 与 config.json
    os.chdir(ROOT_DIR)
    if ROOT_DIR not in sys.path:
        sys.path.insert(0, ROOT_DIR)

    url_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    url = f"http://{url_host}:{args.port}"

    print("=" * 60)
    print("  MySQL 分库跨库检索工具")
    print(f"  访问地址: {url}")
    print("  提示:按 Ctrl+C 停止服务")
    print("=" * 60)

    if args.open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload, log_level="info")


if __name__ == "__main__":
    main()
