"""Open a single macOS Warp tab using a short-lived local Tab Config."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from .model import COMMANDS


class LaunchError(Exception):
    pass


def choose_directory():
    # macOS presents its own picker. No path is accepted from the HTTP client.
    result = subprocess.run([
        "/usr/bin/osascript", "-e",
        'POSIX path of (choose folder with prompt "原项目目录不存在，请选择新的工作目录以在 Warp 恢复会话")',
    ], capture_output=True, text=True, timeout=180)
    if result.returncode:
        if "-128" in result.stderr:
            raise LaunchError("已取消选择目录。")
        raise LaunchError("无法打开目录选择器，请复制命令后手动切换路径。")
    return result.stdout.rstrip("\n")


def tab_config(session, directory, marker):
    if not session.command or not os.path.isabs(directory) or not directory.isprintable():
        raise LaunchError("会话 ID 或目录无效，请检查原记录。")
    exe, flag = COMMANDS[session.provider]
    binary = session.executable or exe
    if session.provider == "cursor":
        target = shutil.which(binary)
        if target and ".grok" in Path(target).resolve().parts:
            raise LaunchError("当前 cursor-agent 指向 Grok，请先恢复原版 Cursor CLI。")
    # Recheck cwd in the shell in case Warp falls back to its default directory.
    # The marker confirms a working tab, not the outcome of the interactive CLI.
    command = " && ".join(shlex.join(args) for args in (
        ["cd", "--", directory], ["/usr/bin/touch", str(marker)], [binary, flag, session.id]
    ))
    if "{{" in command or not command.isprintable():
        raise LaunchError("路径包含 Warp 模板或控制字符，请手动复制命令。")
    return (
        'name = "CLI Sessions"\n'
        '[[panes]]\nid = "main"\ntype = "terminal"\n'
        f'directory = {json.dumps(directory, ensure_ascii=False)}\n'
        f'commands = [{json.dumps(command, ensure_ascii=False)}]\n'
    )


def launch(session, choose=False):
    if sys.platform != "darwin":
        raise LaunchError("一键恢复需要 macOS 和 Warp，请使用复制命令。")
    directory = session.paths[0] if session.paths else ""
    if not os.path.isdir(directory):
        if not choose:
            raise LaunchError("原目录已不存在，请刷新列表并选择新目录。")
        directory = choose_directory()
        if not os.path.isdir(directory):
            raise LaunchError("无法访问所选目录。")
    folder = Path.home() / ".warp/tab_configs"
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cli_sessions_") as tmp:
        marker = Path(tmp) / "ready"
        data = tab_config(session, directory, marker)
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, encoding="utf-8",
                                         prefix="cli_sessions_", suffix=".toml") as config:
            config.write(data)
            config.flush()
            # Allow Warp's directory watcher to pick up the new config.
            time.sleep(0.55)
            url = "warp://tab_config/" + Path(config.name).stem
            result = subprocess.run(["/usr/bin/open", "-b", "dev.warp.Warp-Stable", url],
                                    capture_output=True, timeout=10)
            if result.returncode:
                raise LaunchError("无法打开 Warp，请确认已安装 Warp 正式版。")
            for _ in range(150):
                if marker.exists():
                    return
                time.sleep(0.1)
            raise LaunchError("尚未确认 Warp 已进入项目，请检查新标签页及 Warp 版本。")
