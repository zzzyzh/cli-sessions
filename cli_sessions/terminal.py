"""Resume a local session in Warp or the built-in macOS Terminal."""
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


WARP_ID = "dev.warp.Warp-Stable"
TERMINAL_ID = "com.apple.Terminal"


def detect():
    """Look up Warp Stable without launching it, even outside /Applications."""
    if sys.platform != "darwin":
        return ""
    lookup = (
        'ObjC.import("AppKit"); '
        f'const app = $.NSWorkspace.sharedWorkspace.URLForApplicationWithBundleIdentifier("{WARP_ID}"); '
        'app.isNil() ? "" : app.path.js'
    )
    try:
        result = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", lookup],
                                capture_output=True, text=True, timeout=3, check=True)
        path = result.stdout.strip()
        installed = bool(path) and Path(path).is_dir()
    except (OSError, subprocess.SubprocessError):
        installed = any((base / "Applications/Warp.app").is_dir() for base in (Path("/"), Path.home()))
    return "Warp" if installed else "Terminal"


def choose_directory():
    # macOS presents its own picker. No path is accepted from the HTTP client.
    result = subprocess.run([
        "/usr/bin/osascript", "-e",
        'POSIX path of (choose folder with prompt "原项目目录不存在，请选择新的工作目录以恢复会话")',
    ], capture_output=True, text=True, timeout=180)
    if result.returncode:
        if "-128" in result.stderr:
            raise LaunchError("已取消选择目录。")
        raise LaunchError("无法打开目录选择器，请复制命令后手动切换路径。")
    return result.stdout.rstrip("\n")


def resume_command(session, directory, marker):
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
    if not command.isprintable():
        raise LaunchError("命令包含控制字符，无法自动恢复。")
    return command


def tab_config(session, directory, marker):
    command = resume_command(session, directory, marker)
    if "{{" in command:
        raise LaunchError("路径包含 Warp 模板或控制字符，请手动复制命令。")
    return (
        'name = "CLI Sessions"\n'
        '[[panes]]\nid = "main"\ntype = "terminal"\n'
        f'directory = {json.dumps(directory, ensure_ascii=False)}\n'
        f'commands = [{json.dumps(command, ensure_ascii=False)}]\n'
    )


def _open(bundle, target, marker, name):
    result = subprocess.run(["/usr/bin/open", "-b", bundle, str(target)], capture_output=True, timeout=10)
    if result.returncode:
        raise LaunchError(f"无法打开 {name}，请检查应用或手动复制命令。")
    for _ in range(150):
        if marker.exists():
            return
        time.sleep(0.1)
    # Never retry an accepted launch: the original tab could still start.
    raise LaunchError(f"尚未确认 {name} 已进入项目，请检查终端窗口。")


def _warp(session, directory, marker):
    folder = Path.home() / ".warp/tab_configs"
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    data = tab_config(session, directory, marker)
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, encoding="utf-8",
                                     prefix="cli_sessions_", suffix=".toml") as config:
        config.write(data)
        config.flush()
        # Allow Warp's directory watcher to pick up the new config.
        time.sleep(0.55)
        url = "warp://tab_config/" + Path(config.name).stem
        _open(WARP_ID, url, marker, "Warp")


def _terminal(session, directory, marker):
    # Use a private .command file so Terminal needs no Apple Events access.
    # Interactive login zsh loads user PATH settings such as nvm and .local/bin.
    script = marker.parent / "CLI Sessions.command"
    command = resume_command(session, directory, marker)
    script.write_text("#!/bin/zsh -il\n" + command + "\n", encoding="utf-8")
    script.chmod(0o700)
    _open(TERMINAL_ID, script, marker, "Terminal")


def launch(session, choose=False):
    if sys.platform != "darwin":
        raise LaunchError("一键恢复需要 macOS，请使用复制命令。")
    directory = session.paths[0] if session.paths else ""
    if not os.path.isdir(directory):
        if not choose:
            raise LaunchError("原目录已不存在，请刷新列表并选择新目录。")
        directory = choose_directory()
        if not os.path.isdir(directory):
            raise LaunchError("无法访问所选目录。")
    name = detect()
    with tempfile.TemporaryDirectory(prefix="cli_sessions_") as tmp:
        marker = Path(tmp) / "ready"
        if name == "Warp":
            _warp(session, directory, marker)
        else:
            _terminal(session, directory, marker)
    return name
