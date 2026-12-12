import argparse
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

from .model import normalize
from .server import collect, make_server, payload


def clean(text):
    return "".join(c if c.isprintable() else " " for c in text)


def main():
    parser = argparse.ArgumentParser(description="在本机检索 Codex、agy 和 Cursor CLI 会话")
    parser.add_argument("--port", type=int, default=8790, help="本地端口（默认 8790）")
    parser.add_argument("--path", help="仅返回该工作目录及子目录的会话")
    parser.add_argument("--exact", action="store_true", help="配合 --path，仅匹配当前目录")
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    parser.add_argument("--list", action="store_true", help="在终端列出会话并退出")
    parser.add_argument("--search", help="在终端检索会话并退出")
    args = parser.parse_args()
    if args.exact and not args.path:
        parser.error("--exact 需要同时指定 --path")
    if not 0 <= args.port <= 65535:
        parser.error("端口应在 0 到 65535 之间")
    home = Path.home()
    root = normalize(args.path) if args.path else ""
    if args.list or args.search is not None:
        items, warnings = collect(home, root, args.exact)
        for warning in warnings:
            print(warning, file=sys.stderr)
        for s in items:
            if args.search and not s.contains(args.search):
                continue
            date = datetime.fromtimestamp(s.updated).strftime("%Y-%m-%d %H:%M") if s.updated else "—"
            print(clean(f"{date}  {s.provider:6}  {s.id}  {s.title}"))
            print("  " + (s.command.replace("\n", " ") or "无法生成恢复命令"))
        return
    try:
        server = make_server(args.port, lambda resume=None: payload(home, root, args.exact, resume=resume))
    except OSError as exc:
        parser.error(f"本地服务启动失败（{exc}），可使用 --port 8791 更换端口")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"CLI Sessions  {url}   按 Ctrl+C 停止服务", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
