<div align="center">

# CLI Sessions

**按项目和关键词找回 CLI 会话，在 Warp 或 macOS 终端中一键继续对话。**

Codex CLI · agy (Antigravity CLI) · Cursor Agent

[快速开始](#快速开始) · [按路径筛选](#按路径筛选) · [恢复会话](#恢复会话) · [数据来源](#数据来源) · [开发与测试](#开发与测试)

</div>

---

记得上周讨论过「导出 PDF」，却忘了当时用的是哪个 CLI？在搜索框输入这几个字，按项目目录缩小范围，再读几轮对话就能确认。选中会话并点击恢复按钮，终端会回到原工作目录并继续对话。

![CLI Sessions 会话检索与恢复界面，使用虚构示例数据](docs/preview.png)

## 快速开始

需要 Python **3.9+**，无需安装 Python 第三方包。无需安装前端依赖或配置 API Key。

```bash
git clone https://github.com/zzzyzh/cli-sessions.git
cd cli-sessions
python3 -m cli_sessions
```

macOS 也可以双击项目根目录的 **`start.command`**。启动后浏览器自动打开 [http://127.0.0.1:8790](http://127.0.0.1:8790)。保持终端运行，按 `Ctrl+C` 停止服务。

```bash
# 使用其他端口，稍后手动打开浏览器
python3 -m cli_sessions --port 8791 --no-open

# 直接在终端检索
python3 -m cli_sessions --list --search "导出 PDF"
```

## 按路径筛选

页面中可按 CLI 或项目目录筛选，也可以直接搜索标题、对话正文、路径或部分 ID。点击左侧「工作目录」旁的设置按钮，选择或输入路径，勾选是否包含子目录，再点「固定并筛选」。浏览器会在本地记住这一个目录，下次打开时自动使用。点击「取消固定」即可移除。

按 `/` 聚焦搜索框，按 `↑` 或 `↓` 切换会话。长对话可用「正文匹配」旁的箭头跳到命中位置，或切换「仅看提问」。

想让页面只显示某个目录下的会话，可以在启动时传入 `--path`。路径包含空格时，请保留引号。

```bash
# 包含项目和各级子目录
python3 -m cli_sessions --path "$HOME/Projects/my app"

# 仅保留工作目录正好为该项目的会话
python3 -m cli_sessions --path "$HOME/Projects/my app" --exact

# 在终端中查找当前目录及其子目录下的会话
python3 -m cli_sessions --list --path . --search "测试"
```

例如，选择 `/work/app` 时，默认会匹配 `/work/app/src`，不会匹配 `/work/app-old`。筛选依据是 CLI 记录的工作目录。仅在对话中提到该目录的记录不会因此入选。

## 恢复会话

1. 选中会话，核对对话内容、工作目录和 ID。
2. macOS 会自动检测终端应用，按钮会显示实际使用的应用。请确保对应 CLI 在该终端中可用。
   - **在 Warp 恢复** · 检测到 Warp 正式版时，使用 [Tab Config 深链接](https://docs.warp.dev/terminal/windows/tab-configs/) 新开一个 **Terminal 模式** 的标签页，不改变 Warp 的全局默认模式。
   - **在 Terminal 恢复** · 未检测到 Warp 正式版时，使用 macOS 自带的「终端」和交互式登录 zsh，无需安装 Warp。
3. 原目录不可用时，点击 **「选择目录并恢复」**，在系统弹窗中指定项目现在的位置。选择仅用于本次启动，不会改写会话记录。原 CLI 若按工作区隔离会话，可能仍需使用原目录。

其他终端可以点「复制命令」并粘贴执行，也能单独复制会话 ID。

| 来源 | 恢复命令 |
| --- | --- |
| Codex CLI | `codex resume <ID>` |
| agy | `agy --resume <ID>` |
| Cursor Agent | `cursor-agent --resume <ID>` |

点击恢复按钮后，本地服务会重新查询当前范围内的会话，根据记录生成命令。网页不能传入自定义命令或路径。Warp 使用 `~/.warp/tab_configs/` 下的临时配置，系统终端使用私有临时目录中的 `.command` 文件。确认进入目录或等待超时后，服务会清理临时文件。实际恢复结果以终端中的 CLI 输出为准。

恢复会话需要本机仍有对应的 CLI 和会话数据。若 `cursor-agent` 已指向 Grok，而本机仍保留原版 Cursor Agent，生成的命令会使用原版程序的完整路径。

## 数据来源

| 来源 | 默认位置 | 读取内容 |
| --- | --- | --- |
| Codex CLI | `~/.codex/`，支持 `CODEX_HOME` | 会话索引、消息历史与本地会话日志，排除桌面端和子任务 |
| agy | `~/.gemini/antigravity-cli/` | `conversation_summaries.db` 中的摘要、工作区和可用的对话索引 |
| Cursor Agent | `~/.cursor/chats/` | `meta.json`、`store.db` 中的消息和可用的 `prompt_history.json` |

- **Codex** 优先读取 SQLite 索引。需要直接读取 `.jsonl.zst` 压缩日志时，请使用 Python 3.14+ 或安装 `zstd` 命令。
- **agy** 的同一会话可以关联多个工作目录。筛选时任一目录匹配即可，恢复命令使用第一个目录。缺少正文索引时只展示摘要。
- **Cursor** 按本地消息写入顺序展示文本，重试或分支可能使预览与恢复后的内容略有差异。读不到正文时，程序会尝试读取提问历史。

程序只读访问本机记录，服务仅监听 `127.0.0.1`。对话和项目路径可能包含隐私，请勿将本地服务转发到公网。仓库中的预览图和测试数据均为虚构示例。

**找不到某次对话？** 先清除关键词与目录筛选，确认启动命令是否指定了 `--path`，再刷新列表。各 CLI 的本地格式可能随版本变化。如果只有摘要或提问记录，能检索到的正文也会受限。

## 开发与测试

```text
cli_sessions/
├── __main__.py    命令行入口
├── server.py      本地 HTTP 服务
├── terminal.py    终端检测、启动与工作目录选择
├── model.py       统一会话结构、路径处理和恢复命令
├── codex.py       Codex 会话读取
├── sources.py     agy 和 Cursor 会话读取
└── static/        网页界面
tests/             自动化测试
```

在项目根目录运行测试或查看完整参数。

```bash
python3 -m unittest discover -s tests
python3 -m cli_sessions --help
```
