// 与你同行 —— 《三魂-七魄》里的 MC 伙伴页面
const bridge = window.AstrBotPluginView;
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

let last = null;

function toast(msg, ms = 2600) {
  const t = $("toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), ms);
}

function ago(sec) {
  if (sec == null) return "从没同步过";
  if (sec < 5) return "刚刚同步";
  if (sec < 60) return `${Math.round(sec)} 秒前同步`;
  if (sec < 3600) return `${Math.floor(sec / 60)} 分钟前同步`;
  if (sec < 86400) return `${Math.floor(sec / 3600)} 小时前同步`;
  return `${Math.floor(sec / 86400)} 天前同步`;
}

function hhmm(ts) {
  const d = new Date(ts * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

const num = (v) => (typeof v === "number" && isFinite(v) ? v : null);

// 需求类数值都是 0–100，越高越需要
const BARS = [
  { key: "health", label: "生命", grad: "#e0567a,#ff7a6b" },
  { key: "hunger", label: "饥饿", grad: "#c99a4a,#f0c86b", hint: "越高越饿" },
  { key: "thirst", label: "口渴", grad: "#3f8fd8,#7cc4ff", hint: "越高越渴" },
  { key: "fatigue", label: "疲劳", grad: "#7b5ad8,#c3a6ff", hint: "越高越累" },
  { key: "sleepiness", label: "困意", grad: "#5a5f9e,#9aa3ff", hint: "越高越困" },
  { key: "sleep", label: "睡眠" },
];
const SLEEP_TYPES = { bed: "在床上睡", ground: "席地而睡", forced: "昏睡" };

function renderStatus(s) {
  last = s;
  const c = s.companion || {};
  const dot = $("dot");
  dot.className = "dot " + (s.online ? "on" : "off");
  const head = [];
  if (!s.enabled) head.push("桥接已关闭");
  else if (!s.bridge_running) head.push(`桥接没有启动（端口 ${s.port} 可能被占用）`);
  else head.push(s.online ? "MC 在线" : "MC 离线");
  if (s.enabled) head.push(ago(s.ago));
  if (s.online && c.dimension) head.push(c.dimension);
  if (s.online && s.clock) head.push(s.clock);
  $("headline").textContent = head.join(" · ");

  $("name").textContent = s.name || "伙伴";
  if (c.present && c.x != null) {
    $("where").innerHTML = `坐标 (${Math.round(c.x)}, ${Math.round(c.y)}, ${Math.round(c.z)}) · ${esc(c.dimension || "")}`;
  } else {
    $("where").textContent = s.online ? "不在世界里" : "等模组连上来";
  }
  const d = s.doing || {};
  $("doing").innerHTML = `正在做：<b>${esc(d.text || "—")}</b>` + (d.source ? ` <span>（${esc(d.source)}）</span>` : "");

  $("bars").innerHTML = BARS.map((b) => {
    if (b.key === "sleep") {
      const v = c.sleeping ? SLEEP_TYPES[c.sleep_type] || "在睡觉" : "醒着";
      return `<div class="b"><div class="l"><span>睡眠</span><span>${esc(v)}</span></div><div class="t"><i style="width:${c.sleeping ? 100 : 0}%;background:linear-gradient(90deg,#3b3d8f,#7a7fd8)"></i></div></div>`;
    }
    let v = num(c[b.key]);
    let shown = "—";
    let pct = 0;
    if (b.key === "health") {
      const max = num(c.max_health) || 20;
      if (v != null) {
        shown = `${Math.round(v * 10) / 10} / ${max}`;
        pct = (v / max) * 100;
      }
    } else if (v != null) {
      shown = String(Math.round(v));
      pct = v;
    }
    pct = Math.max(0, Math.min(100, pct));
    return `<div class="b"><div class="l"><span>${b.label}</span><span>${shown}</span></div>
      <div class="t"><i style="width:${pct.toFixed(1)}%;background:linear-gradient(90deg,${b.grad})"></i></div>
      ${b.hint ? `<div class="h">${b.hint}</div>` : ""}</div>`;
  }).join("");

  const ev = s.events || [];
  $("events").innerHTML = ev.length
    ? ev.map((e) => `<li><time>${hhmm(e.at)}</time><span><span class="tag${e.urgent ? " urgent" : ""}">${esc(e.tag)}</span>${esc(e.text)}</span></li>`).join("")
    : '<p class="empty">还没有记录。模组连上后，这里会显示它经历的事。</p>';

  const players = s.players || [];
  const following = d.text && d.text.startsWith("跟随 ") ? d.text.slice(3) : "";
  const box = $("players");
  box.innerHTML = "";
  if (!players.length) {
    box.innerHTML = `<p class="empty">${s.online ? "现在没有玩家在线。" : "MC 离线。"}</p>`;
  }
  players.forEach((name) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "pl" + (name === following ? " active" : "");
    b.textContent = name === following ? `${name} · 跟随中` : name;
    b.disabled = !s.online;
    b.addEventListener("click", () => act({ type: "follow", player: name }, `让它去跟着 ${name}`));
    box.appendChild(b);
  });
}

async function act(body, okText) {
  try {
    await bridge.apiPost("mc/action", body);
    toast(okText);
    refresh();
  } catch (e) {
    toast(e.message);
  }
}

async function refresh() {
  try {
    renderStatus(await bridge.apiGet("mc/status"));
  } catch (e) {
    $("headline").textContent = `读取失败：${e.message}`;
  }
}

// ---------------- 设置 ----------------
async function loadSettings() {
  let res;
  try {
    res = await bridge.apiGet("mc/settings");
  } catch (e) {
    toast(e.message);
    return;
  }
  const form = $("settings");
  form.innerHTML = "";
  res.items.forEach((it) => {
    const row = document.createElement("div");
    row.className = "row";
    const name = document.createElement("div");
    name.innerHTML = `${esc(it.label)}${it.hint ? `<div class="h">${esc(it.hint)}</div>` : ""}`;
    row.appendChild(name);
    row.appendChild(control(it, row));
    form.appendChild(row);
  });
}

function control(it, row) {
  if (it.type === "bool") {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "tg" + (it.value ? " on" : "");
    b.setAttribute("role", "switch");
    b.setAttribute("aria-checked", String(!!it.value));
    b.setAttribute("aria-label", it.label);
    b.addEventListener("click", async () => {
      const v = !it.value;
      if (await save(it, v, row)) {
        it.value = v;
        b.classList.toggle("on", v);
        b.setAttribute("aria-checked", String(v));
      }
    });
    return b;
  }
  const wrap = document.createElement("label");
  wrap.className = "in";
  const input = document.createElement("input");
  input.type = it.type === "secret" ? "password" : it.type === "int" ? "number" : "text";
  input.value = it.value ?? "";
  if (it.type === "secret") input.placeholder = it.has_value ? "已设置，输入新的可替换" : "还没设置";
  wrap.appendChild(input);
  if (it.unit) {
    const u = document.createElement("span");
    u.className = "u";
    u.textContent = it.unit;
    wrap.appendChild(u);
  }
  input.addEventListener("change", async () => {
    const v = input.value.trim();
    if (!v && it.type !== "string") {
      input.value = it.value ?? "";
      return;
    }
    const saved = await save(it, v, row);
    if (saved && it.type === "secret") {
      input.value = "";
      input.placeholder = "已设置，输入新的可替换";
    } else if (saved) {
      input.value = saved.value;
      it.value = saved.value;
    }
  });
  input.addEventListener("keydown", (e) => e.key === "Enter" && (e.preventDefault(), input.blur()));
  return wrap;
}

async function save(it, value, row) {
  try {
    const res = await bridge.apiPost("settings", { key: it.key, value });
    row.classList.remove("error");
    toast(["mc_enabled", "mc_port", "mc_token"].includes(it.key) ? "已保存，桥接正在重启" : "已保存", 1600);
    if (["mc_enabled", "mc_port", "mc_token"].includes(it.key)) setTimeout(refresh, 800);
    return res;
  } catch (e) {
    row.classList.add("error");
    toast(e.message);
    return null;
  }
}

$("check").addEventListener("click", async () => {
  await refresh();
  if (!last) return;
  if (!last.enabled) toast("桥接已关闭，先打开“启用 MC 桥接”。", 3500);
  else if (!last.bridge_running) toast(`桥接没有启动，端口 ${last.port} 可能被占用。`, 3500);
  else if (last.online) toast(`连接正常，${ago(last.ago)}。`);
  else toast(`插件在端口 ${last.port} 等待中，但模组还没连上来。检查模组配置里的端口和密钥。`, 4500);
});
$("stop").addEventListener("click", () => act({ type: "stop" }, "让它停下了"));

await bridge.ready();
refresh();
loadSettings();
setInterval(() => !document.hidden && refresh(), 3000);
