"use strict";
const $ = (id) => document.getElementById(id);
const icon = (name) => '<svg aria-hidden="true"><use href="/icons.svg#' + name + '"/></svg>';
document.querySelectorAll("[data-icon]").forEach((node) => (node.outerHTML = icon(node.dataset.icon)));
const names = { all: "全部会话", codex: "Codex", agy: "agy", cursor: "Cursor" };
const marks = {
  codex:
    '<path d="M5 2h14a3 3 0 0 1 3 3v14a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V5a3 3 0 0 1 3-3Z"/><path d="m7 8 4 4-4 4m6 0h4" fill="none" stroke="white" stroke-width="2"/>',
  agy: '<path d="M1 19C6 18 7 4 12 4s6 14 11 15c-6 3-9-8-11-8S7 22 1 19Z"/>',
  cursor:
    '<path d="m12 1 10 5.8-10 5.8L2 6.8Z"/><path d="M2 8.2 11.4 14v9L2 17.3Z" opacity=".6"/><path d="M22 8.2 12.6 14v9l9.4-5.7Z"/>',
};
function logo(key) {
  if (key === "all") return icon("Layers3");
  return '<svg class="logo ' + key + '" viewBox="0 0 24 24" aria-hidden="true">' + marks[key] + "</svg>";
}
const esc = (text) =>
  String(text).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const storage = {
  get(key) {
    try {
      return localStorage.getItem(key) || "";
    } catch {
      return "";
    }
  },
  set(key, val) {
    try {
      localStorage.setItem(key, val);
    } catch {
      toast("浏览器未保存偏好");
    }
  },
};
let sessions = [],
  results = [],
  paths = [],
  selected,
  provider = "all",
  directory = "";
let home = "",
  root = "",
  pinned = "",
  exact = false,
  query = "",
  userOnly = false;
let pinKey, toastTimer, matchIndex;
let resumeToken = "", terminalName = "", opening = false;
function toast(message) {
  $("toast").textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").textContent = ""), 2200);
}
function setTheme(theme) {
  document.documentElement.classList.toggle("dark", theme === "dark");
  $("theme").innerHTML = icon(theme === "dark" ? "Sun" : "Moon");
}
setTheme(storage.get("theme"));
$("theme").onclick = () => {
  const theme = document.documentElement.classList.contains("dark") ? "light" : "dark";
  setTheme(theme);
  storage.set("theme", theme);
};
function short(path) {
  return path === home || path.startsWith(home + "/") ? "~" + path.slice(home.length) : path;
}
const leaf = (path) => (path ? short(path).split("/").pop() || "/" : "未知目录");
const key = (s) => s && s.provider + "/" + s.id;
const within = (path, dir) => dir === "/" || path === dir || path.startsWith(dir + "/");
const covers = (s, dir) => !dir || s.paths.some((p) => (exact ? p === dir : within(p, dir)));
function highlight(text) {
  if (!query) return esc(text);
  const parts = [];
  let start = 0,
    i;
  const lower = text.toLowerCase();
  while ((i = lower.indexOf(query, start)) !== -1) {
    parts.push(esc(text.slice(start, i)), "<mark>", esc(text.slice(i, i + query.length)), "</mark>");
    start = i + query.length;
  }
  return parts.join("") + esc(text.slice(start));
}
function filterMenu() {
  const scoped = sessions.filter((s) => covers(s, directory));
  $("providers").innerHTML = Object.entries(names)
    .map(([id, name]) => {
      const count = scoped.filter((s) => id === "all" || s.provider === id).length;
      return (
        '<button data-source="' +
        id +
        '" class="' +
        (id === provider ? "on" : "") +
        '">' +
        logo(id) +
        name +
        "<small>" +
        count +
        "</small></button>"
      );
    })
    .join("");
  const eligible = sessions.filter((s) => provider === "all" || s.provider === provider);
  function folder(dir, label, glyph, count) {
    return (
      '<button data-dir="' +
      esc(dir) +
      '" title="' +
      esc(dir || root || label) +
      '" class="' +
      (directory === dir ? "on " : "") +
      (dir && dir === pinned ? "pinned" : "") +
      '">' +
      icon(glyph) +
      '<span class="cut">' +
      esc(label) +
      "</span><small>" +
      count +
      "</small></button>"
    );
  }
  $("scope").innerHTML = folder("", root ? short(root) : "全部目录", "Folders", eligible.length);
  const dirs = [...new Set([pinned, directory, ...paths].filter(Boolean))];
  const labels = dirs.map(leaf);
  $("folders").innerHTML = dirs
    .map((d, i) => {
      const count = eligible.filter((s) => covers(s, d)).length;
      const label = labels.indexOf(labels[i]) === labels.lastIndexOf(labels[i]) ? labels[i] : short(d);
      return count || d === pinned || d === directory
        ? folder(d, label, d === pinned ? "Pin" : "Folder", count)
        : "";
    })
    .join("");
  $("filters").innerHTML =
    (provider === "all" ? "" : '<button data-source="all">' + names[provider] + icon("X") + "</button>") +
    (directory
      ? '<button data-dir="" title="' +
        esc(directory) +
        '"><span class="cut">' +
        esc(short(directory)) +
        "</span>" +
        icon("X") +
        "</button>"
      : "") +
    (directory
      ? '<button id="pin" title="' +
        (directory === pinned ? "取消固定" : "固定此路径") +
        '">' +
        icon(directory === pinned ? "PinOff" : "Pin") +
        (directory === pinned ? "取消固定" : "固定") +
        "</button>"
      : "") +
    (directory ? '<button id="mode">' + (exact ? "仅本目录" : "含子目录") + "</button>" : "");
}
function savePin() {
  storage.set(pinKey, pinned ? JSON.stringify({ path: pinned, exact }) : "");
}
function update(reset = true) {
  results = sessions.filter(
    (s) =>
      (provider === "all" || s.provider === provider) &&
      covers(s, directory) &&
      (!query || s.index.includes(query)),
  );
  const old = key(selected);
  selected = results.find((s) => key(s) === old) || results[0];
  filterMenu();
  renderList();
  if (reset) $("list").scrollTop = 0;
  renderDetail();
  if (selected && (!reset || selected !== results[0]))
    document.querySelector(".card.on")?.scrollIntoView({ block: "nearest" });
}
function dateLabel(date) {
  const day = new Date();
  if (day.toDateString() === date.toDateString()) return "今天";
  day.setDate(day.getDate() - 1);
  if (day.toDateString() === date.toDateString()) return "昨天";
  return date.getFullYear() + " 年 " + (date.getMonth() + 1) + " 月";
}
const pad = (n) => String(n).padStart(2, "0");
const time = (d) => pad(d.getHours()) + ":" + pad(d.getMinutes());
const md = (d) => pad(d.getMonth() + 1) + "-" + pad(d.getDate());
function renderList() {
  $("count").textContent = results.length;
  let last = "";
  $("list").innerHTML =
    results
      .map((s, i) => {
        const date = new Date(s.updated * 1000);
        const group = s.updated ? dateLabel(date) : "时间未知";
        const heading = group === last ? "" : '<div class="group">' + group + "</div>";
        last = group;
        const stamp = !s.updated ? "—" : group.endsWith("月") ? md(date) : time(date);
        const found =
          query &&
          !s.title.toLowerCase().includes(query) &&
          s.messages.find(([, t]) => t.toLowerCase().includes(query));
        let snippet = "";
        if (found) {
          const at = found[1].toLowerCase().indexOf(query);
          snippet =
            '<div class="snippet">' +
            (at > 18 ? "…" : "") +
            highlight(found[1].slice(Math.max(0, at - 18), at + 55)) +
            "</div>";
        }
        return (
          heading +
          '<button class="card ' +
          (s === selected ? "on" : "") +
          '" data-row="' +
          i +
          '"><div class="row">' +
          logo(s.provider) +
          names[s.provider] +
          "<time>" +
          stamp +
          "</time></div><strong>" +
          highlight(s.title) +
          "</strong>" +
          snippet +
          '<div class="row dir">' +
          icon("Folder") +
          '<span class="cut" title="' +
          esc(s.paths.join("\n")) +
          '">' +
          esc(leaf(s.paths[0])) +
          "</span><span>" +
          s.turns +
          " 轮</span></div></button>"
        );
      })
      .join("") ||
    '<div class="blank">' + icon("TextSearch") + '没有匹配的会话<button id="reset">清除筛选</button></div>';
}
function select(i) {
  if (!results[i]) return;
  selected = results[i];
  document.querySelector(".card.on")?.classList.remove("on");
  const card = document.querySelector('[data-row="' + i + '"]');
  card.classList.add("on");
  card.scrollIntoView({ block: "nearest" });
  renderDetail();
}
function renderDetail() {
  const s = selected,
    i = results.indexOf(s);
  $("position").textContent = s ? i + 1 + " / " + results.length : "";
  $("prev").disabled = i <= 0;
  $("next").disabled = i < 0 || i >= results.length - 1;
  $("crumb").innerHTML = s
    ? logo(s.provider) + "<b>" + names[s.provider] + "</b>" + icon("ChevronRight") + "会话详情"
    : "会话详情";
  $("detail").scrollTop = 0;
  if (!s) {
    $("detail").innerHTML = '<div class="blank">' + icon("MessagesSquare") + "暂无会话可预览</div>";
    return;
  }
  const date = new Date(s.updated * 1000);
  const stamp = s.updated ? date.getFullYear() + "-" + md(date) + " " + time(date) : "未知时间";
  const dirs = s.paths
    .map(
      (d) =>
        '<button data-dir="' +
        esc(d) +
        '" title="筛选此目录 · ' +
        esc(d) +
        '">' +
        icon("Folder") +
        "<span>" +
        highlight(short(d)) +
        "</span></button>",
    )
    .join("");
  const resumeButton = resumeToken
    ? '<button id="resume" class="copy" ' + (opening ? "disabled" : "") +
      ' title="使用' + terminalName + '恢复此会话">' + icon("ArrowUpRight") +
      (s.missing ? "选择目录并恢复" : "在 " + terminalName + " 恢复") + "</button>"
    : "";
  const command = s.command
    ? '<div class="command"><header>' +
      icon("SquareTerminal") +
      '恢复命令<button class="copy" data-copy="command">' +
      icon("Copy") +
      "复制命令</button>" + resumeButton + "</header><pre><b>$</b><span>" +
      esc(s.command).replace(/^(cd|codex|cursor-agent|agy) /gm, "<em>$1</em> ") +
      "</span></pre></div>"
    : '<div class="notice">会话 ID 或路径含异常字符，无法生成恢复命令。</div>';
  $("detail").innerHTML =
    '<div class="content"><h1>' +
    highlight(s.title) +
    '</h1><div class="meta">' +
    dirs +
    '<div class="row">' +
    icon("Clock3") +
    stamp +
    "</div></div>" +
    '<div class="identity">Session ID<button data-copy="id" title="复制会话 ID"><code>' +
    highlight(s.id) +
    "</code>" +
    icon("Copy") +
    "</button></div>" +
    command +
    (s.missing ? '<div class="notice">原工作目录不可用。' +
      (resumeToken ? '请选择项目现在的位置，本次选择不会改写历史记录。' : '请先切换到新目录再执行恢复命令。') +
      '</div>' : "") +
    '<div id="launchStatus" role="status"></div>' +
    (s.note ? '<div class="notice">' + esc(s.note) + "</div>" : "") +
    '<header class="history"><strong>对话记录</strong><span>' +
    s.turns +
    ' 轮</span><button id="only">' +
    icon("ListFilter") +
    '仅看提问</button></header><div id="hits"></div><div id="messages"></div></div>';
  renderMessages();
}
function renderMessages() {
  const s = selected;
  $("only").classList.toggle("on", userOnly);
  $("only").setAttribute("aria-pressed", String(userOnly));
  $("messages").innerHTML =
    s.messages
      .map(([role, text], i) => {
        const user = role === "user";
        if (!user && userOnly) return "";
        const long = text.length > 850 && !(query && text.toLowerCase().includes(query));
        return (
          '<div class="entry"><div class="avatar ' +
          (user ? "you" : "") +
          '">' +
          (user ? icon("UserRound") : logo(s.provider)) +
          "</div><section><header>" +
          (user ? "你" : names[s.provider]) +
          '<button class="icon" title="复制消息" data-copy="' +
          i +
          '">' +
          icon("Copy") +
          "</button></header><p>" +
          highlight(long ? text.slice(0, 810) + "…" : text) +
          "</p>" +
          (long
            ? '<button class="expand" data-expand="' + i + '">展开全文 ' + icon("ChevronDown") + "</button>"
            : "") +
          "</section></div>"
        );
      })
      .join("") || '<div class="blank">没有可预览的消息</div>';
  matchIndex = -1;
  const count = $("messages").querySelectorAll("mark").length;
  $("hits").innerHTML = count
    ? '正文匹配 <span id="hitCount">' +
      count +
      ' 处</span><button class="icon" id="hitPrev" title="上一处">' +
      icon("ArrowUp") +
      '</button><button class="icon" id="hitNext" title="下一处">' +
      icon("ArrowDown") +
      "</button>"
    : "";
  if (count) {
    $("hitNext").onclick = () => jump(1);
    $("hitPrev").onclick = () => jump(matchIndex < 0 ? 0 : -1);
  }
}
function jump(delta) {
  const hits = $("messages").querySelectorAll("mark");
  if (!hits.length) return;
  hits[matchIndex]?.classList.remove("active");
  matchIndex = (matchIndex + delta + hits.length) % hits.length;
  hits[matchIndex].classList.add("active");
  hits[matchIndex].scrollIntoView({ block: "center" });
  $("hitCount").textContent = matchIndex + 1 + " / " + hits.length;
}
async function resume(s) {
  if (opening || !resumeToken) return;
  const status = $("launchStatus");
  opening = true;
  $("resume").disabled = true;
  status.textContent = s.missing ? "请在系统窗口中选择项目目录…" : "正在打开 " + terminalName + "…";
  try {
    const response = await fetch("/api/resume", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CLI-Sessions": resumeToken },
      body: JSON.stringify({ provider: s.provider, id: s.id, choose: !!s.missing }),
    });
    if (response.status === 403) {
      status.textContent = "服务已重启，请刷新列表后重试。";
      return;
    }
    const { message } = await response.json();
    status.textContent = response.ok ? "" : message;
    if (response.ok || !status.isConnected) toast(message);
  } catch {
    status.textContent = "连接本地服务失败，请检查服务或手动复制命令。";
  } finally {
    opening = false;
    if ($("resume")) $("resume").disabled = false;
  }
}
async function copyValue(id) {
  const text = ["id", "command"].includes(id) ? selected[id] : selected.messages[Number(id)][1];
  try {
    await navigator.clipboard.writeText(text);
    toast(id === "id" ? "已复制会话 ID" : id === "command" ? "已复制恢复命令" : "已复制消息");
  } catch {
    window.prompt("请手动复制", text);
  }
}
document.addEventListener("click", (ev) => {
  const button = ev.target.closest("button");
  if (!button) return;
  const d = button.dataset;
  if ("row" in d) {
    select(Number(d.row));
    document.body.classList.add("reading");
  } else if ("source" in d || "dir" in d) {
    if ("source" in d) provider = d.source;
    if ("dir" in d) directory = d.dir;
    document.body.classList.remove("menu", "reading");
    update();
  } else if ("copy" in d) copyValue(d.copy);
  else if (button.id === "resume") resume(selected);
  else if ("expand" in d) {
    button.previousElementSibling.innerHTML = highlight(selected.messages[Number(d.expand)][1]);
    button.remove();
  } else if ("option" in d) {
    $("directory").value = short(d.option);
    $("apply").disabled = false;
  } else if (button.id === "only") {
    userOnly = !userOnly;
    renderMessages();
  } else if (button.id === "pin") {
    pinned = pinned === directory ? "" : directory;
    savePin();
    filterMenu();
    toast(pinned ? "下次打开时将自动筛选此目录" : "已取消固定");
  } else if (button.id === "mode") {
    exact = !exact;
    if (directory === pinned) savePin();
    update();
  } else if (button.id === "reset") {
    directory = query = $("search").value = "";
    provider = "all";
    update();
  }
});
function resolvePath() {
  let input = $("directory").value.trim();
  if (input === "~" || input.startsWith("~/")) input = home + input.slice(1);
  if (!input.startsWith("/")) return "";
  const parts = [];
  for (const part of input.split("/")) {
    if (part === "..") parts.pop();
    else if (part && part !== ".") parts.push(part);
  }
  return "/" + parts.join("/");
}
function renderOptions() {
  const input = $("directory").value.trim().toLowerCase();
  $("options").innerHTML = paths
    .filter(
      (path) => !input || short(path).toLowerCase().includes(input) || path.toLowerCase().includes(input),
    )
    .map(
      (path) => '<button data-option="' + esc(path) + '">' + icon("Folder") + esc(short(path)) + "</button>",
    )
    .join("");
  $("apply").disabled = !resolvePath();
}
$("choose").onclick = () => {
  $("directory").value = short(directory);
  $("nested").checked = !exact;
  renderOptions();
  $("picker").showModal();
  $("directory").select();
};
$("directory").oninput = renderOptions;
$("directory").onkeydown = (ev) => {
  if (ev.key === "Enter") $("apply").click();
};
$("apply").onclick = () => {
  if (!resolvePath()) return;
  pinned = directory = resolvePath();
  exact = !$("nested").checked;
  savePin();
  $("picker").close();
  document.body.classList.remove("menu", "reading");
  update();
};
$("closePicker").onclick = () => $("picker").close();
$("menu").onclick = () => document.body.classList.add("menu");
$("shade").onclick = $("closeMenu").onclick = () => document.body.classList.remove("menu");
$("back").onclick = () => document.body.classList.remove("reading");
$("search").oninput = () => {
  query = $("search").value.trim().toLowerCase();
  selected = null;
  update();
};
$("prev").onclick = () => select(results.indexOf(selected) - 1);
$("next").onclick = () => select(results.indexOf(selected) + 1);
document.addEventListener("keydown", (e) => {
  if ($("picker").open || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "Escape") document.body.classList.remove("menu", "reading");
  if (e.target.tagName === "INPUT") return;
  if (e.key === "/") {
    e.preventDefault();
    document.body.classList.remove("reading");
    $("search").focus();
  }
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    select(results.indexOf(selected) + (e.key === "ArrowDown" ? 1 : -1));
  }
});
async function load() {
  $("refresh").disabled = true;
  try {
    const res = await fetch("/api/sessions", { headers: { "X-CLI-Sessions": "1" }, cache: "no-store" });
    if (!res.ok) throw Error();
    const data = await res.json();
    sessions = data.sessions;
    resumeToken = data.resumeToken || "";
    terminalName = data.terminal === "Warp" ? "Warp" : "Terminal";
    home = data.home;
    root = data.root;
    if (!pinKey) {
      pinKey = "directory:" + root + ":" + data.exact;
      try {
        const saved = JSON.parse(storage.get(pinKey));
        if (typeof saved.path === "string") {
          pinned = directory = saved.path;
          exact = !!saved.exact;
        }
      } catch {}
    }
    for (const s of sessions) {
      s.index = [s.title, s.id, ...s.paths, ...s.paths.map(short), ...s.messages.map((m) => m[1])]
        .join("\n")
        .toLowerCase();
      s.turns = s.messages.filter((m) => m[0] === "user").length;
    }
    paths = [...new Set(sessions.flatMap((s) => s.paths))];
    $("warning").textContent = data.warnings.join(" · ");
    update(false);
  } catch {
    $("warning").textContent = "读取失败，请检查本地服务后刷新。";
    if (!sessions.length) $("list").textContent = "";
  } finally {
    $("refresh").disabled = false;
  }
}
$("refresh").onclick = load;
load();
