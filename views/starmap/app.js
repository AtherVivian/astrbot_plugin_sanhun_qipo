// 三魂七魄 —— 《三魂-七魄》插件页面
const bridge = window.AstrBotPluginView;
const $ = (id) => document.getElementById(id);
const SVGNS = "http://www.w3.org/2000/svg";

const state = {
  view: "home", // home | soul | self
  soul: null, // alpha | beta_l | beta_r
  section: null, // null=“我”菜单；identity | appearance | personality
  overview: null,
  soulData: null,
  self: null,
  busy: false,
};

// 主页布局（1366×768 画布坐标，按蓝图摆放）
const CENTER = { x: 565, y: 405 };
const STARS = {
  alpha: { x: 565, y: 187, r: 92, title: "本我", colors: ["#ffffff", "#f6ecef", "#c8b8a8", "#6e6258"] },
  beta_r: { x: 850, y: 553, r: 64, title: "超我", colors: ["#ffffff", "#f3e3ea", "#b88f9e", "#5d3f4d"] },
  beta_l: { x: 317, y: 522, r: 66, title: "自我", colors: ["#ffffff", "#eaf2ff", "#e7dca8", "#5c5a3a"] },
};
const WISPS = {
  喜: { x: 700, y: 68, c: ["#ffd9b8", "#fff3e6", "#8fd3e8"] },
  怒: { x: 335, y: 150, c: ["#ff5a3c", "#c1281b", "#4a1a14"] },
  惧: { x: 865, y: 158, c: ["#1fb89a", "#c9b2e6", "#0d5c4e"] },
  哀: { x: 1000, y: 325, c: ["#8fa3c8", "#c79e88", "#3d4766"] },
  爱: { x: 790, y: 660, c: ["#ff8fc0", "#ffe2ee", "#d94d8f"] },
  恶: { x: 190, y: 405, c: ["#9ff0b8", "#e8a3d6", "#7ac7f0"] },
  欲: { x: 430, y: 635, c: ["#d8c070", "#7a3fa0", "#e0e8ff"] },
};

// ---------------- 工具 ----------------
function toast(msg, ms = 2800) {
  const t = $("toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), ms);
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
function el(tag, attrs = {}, ns = SVGNS) {
  const n = ns ? document.createElementNS(ns, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  return n;
}
function flashSaved() {
  const tip = $("savedTip");
  if (!tip) return;
  tip.classList.add("show");
  clearTimeout(flashSaved._t);
  flashSaved._t = setTimeout(() => tip.classList.remove("show"), 1200);
}
function mulberry(seed) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ---------------- 星空背景 ----------------
function drawSky() {
  const c = $("sky");
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = window.innerWidth;
  const h = window.innerHeight;
  c.width = w * dpr;
  c.height = h * dpr;
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.fillStyle = "#000";
  g.fillRect(0, 0, w, h);
  const rnd = mulberry(20261220);
  const n = Math.round((w * h) / 520);
  for (let i = 0; i < n; i++) {
    const x = rnd() * w;
    const y = rnd() * h;
    const big = rnd() < 0.08;
    const r = big ? 0.9 + rnd() * 1.3 : 0.35 + rnd() * 0.7;
    const tint = rnd();
    const a = big ? 0.75 + rnd() * 0.25 : 0.3 + rnd() * 0.5;
    g.fillStyle = tint < 0.55 ? `rgba(255,255,255,${a})` : tint < 0.85 ? `rgba(178,196,255,${a})` : `rgba(140,150,235,${a})`;
    g.beginPath();
    g.ellipse(x, y, r * (big ? 1.25 : 1), r, rnd() * Math.PI, 0, Math.PI * 2);
    g.fill();
  }
}

// ---------------- 图形 ----------------
function ensureGradients() {
  const defs = document.querySelector("svg defs");
  if (defs.querySelector("#g_alpha")) return;
  for (const [k, s] of Object.entries(STARS)) {
    const g = el("radialGradient", { id: `g_${k}`, cx: "50%", cy: "50%", r: "50%" });
    [[0, s.colors[0]], [0.12, s.colors[1]], [0.45, s.colors[2]], [1, s.colors[3]]].forEach(([o, c]) =>
      g.appendChild(el("stop", { offset: o, "stop-color": c })),
    );
    defs.appendChild(g);
  }
  for (const [k, w] of Object.entries(WISPS)) {
    const g = el("linearGradient", { id: `w_${k}`, x1: "0", y1: "0", x2: "1", y2: "1" });
    [[0, w.c[0]], [0.55, w.c[1]], [1, w.c[2]]].forEach(([o, c]) => g.appendChild(el("stop", { offset: o, "stop-color": c })));
    defs.appendChild(g);
  }
}

/** 四芒星：外层柔光 + 主体渐变 + 内层亮芯 */
function starGraphic(key, r) {
  const g = el("g", { class: "twinkle" });
  const s = r / 100;
  g.appendChild(el("use", { href: "#starShape", fill: `url(#g_${key})`, transform: `scale(${s * 1.04})`, filter: "url(#blur3)", opacity: "0.7" }));
  g.appendChild(el("use", { href: "#starShape", fill: `url(#g_${key})`, transform: `scale(${s})` }));
  g.appendChild(el("use", { href: "#starShape", fill: "#fff", transform: `scale(${s * 0.42})`, opacity: "0.85", filter: "url(#soft)" }));
  return g;
}

/** “我”：紫蓝色星球 */
function planetGraphic(r) {
  const g = el("g");
  g.appendChild(el("circle", { r: r * 1.06, fill: "#4a3a9a", opacity: "0.35", filter: "url(#blur7)" }));
  g.appendChild(el("circle", { r, fill: "url(#planetBody)", filter: "url(#soft)" }));
  g.appendChild(el("ellipse", { cx: -r * 0.28, cy: r * 0.12, rx: r * 0.55, ry: r * 0.42, fill: "#b03a9c", opacity: "0.45", filter: "url(#blur7)" }));
  g.appendChild(el("ellipse", { cx: r * 0.32, cy: r * 0.2, rx: r * 0.45, ry: r * 0.5, fill: "#3a55c8", opacity: "0.45", filter: "url(#blur7)" }));
  g.appendChild(el("ellipse", { cx: r * 0.1, cy: -r * 0.42, rx: r * 0.42, ry: r * 0.24, fill: "#fff", opacity: "0.92", filter: "url(#blur3)", transform: "rotate(-6)" }));
  g.appendChild(el("ellipse", { cx: r * 0.12, cy: -r * 0.4, rx: r * 0.5, ry: r * 0.3, fill: "#e8d9a0", opacity: "0.35", filter: "url(#blur7)" }));
  return g;
}

function wispGraphic(name, scale = 1) {
  const g = el("g", { class: "float" });
  g.style.animationDelay = `${(name.charCodeAt(0) % 7) * -0.9}s`;
  g.appendChild(el("use", { href: "#wispShape", fill: `url(#w_${name})`, transform: `scale(${scale * 1.08})`, filter: "url(#blur3)", opacity: "0.65" }));
  g.appendChild(el("use", { href: "#wispShape", fill: `url(#w_${name})`, transform: `scale(${scale})`, filter: "url(#soft)" }));
  return g;
}

function emblemSvg(kind) {
  ensureGradients();
  const svg = el("svg", { viewBox: "-110 -110 220 220" });
  svg.appendChild(kind === "self" ? planetGraphic(78) : starGraphic(kind, 104));
  return svg;
}

// ---------------- 主页 ----------------
function renderHome() {
  ensureGradients();
  const links = $("links");
  const nodes = $("nodes");
  links.innerHTML = "";
  nodes.innerHTML = "";
  links.setAttribute("class", "links");
  const line = (a, b, cut = 0) => {
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const len = Math.hypot(dx, dy) || 1;
    const ca = (a.cut ?? cut) / len;
    const cb = (b.cut ?? cut) / len;
    links.appendChild(el("line", { x1: a.x + dx * ca, y1: a.y + dy * ca, x2: b.x - dx * cb, y2: b.y - dy * cb }));
  };
  const C = { ...CENTER, cut: 58 };
  for (const s of Object.values(STARS)) line(C, { ...s, cut: s.r * 0.25 });
  for (const w of Object.values(WISPS)) line(C, { ...w, cut: 26 });
  // 三魂之间的连线
  line({ x: STARS.alpha.x - 75, y: STARS.alpha.y + 105 }, { x: STARS.beta_l.x + 55, y: STARS.beta_l.y - 70 });
  line({ x: STARS.alpha.x + 90, y: STARS.alpha.y + 100 }, { x: STARS.beta_r.x - 40, y: STARS.beta_r.y - 60 });
  line({ x: STARS.beta_l.x + 68, y: STARS.beta_l.y + 2 }, { x: STARS.beta_r.x - 66, y: STARS.beta_r.y - 2 });

  const emo = Object.fromEntries((state.overview?.emotions || []).map((e) => [e.name, e.value]));
  // 七魄
  for (const [name, w] of Object.entries(WISPS)) {
    const v = emo[name] ?? 0;
    const g = el("g", { class: "node wisp", transform: `translate(${w.x},${w.y})`, tabindex: "0", "aria-label": `${name}：${Math.round(v)}` });
    const body = el("g", { class: "body", opacity: (0.14 + 0.86 * Math.max(0, Math.min(100, v)) / 100).toFixed(2) });
    body.appendChild(wispGraphic(name, 1.15));
    g.appendChild(body);
    g.appendChild(el("rect", { x: -32, y: -34, width: 64, height: 66, fill: "transparent" }));
    bindHover(g, { x: w.x, y: w.y, r: 38 }, `${name}：${Math.round(v)}`);
    nodes.appendChild(g);
  }
  // 三魂
  for (const [key, s] of Object.entries(STARS)) {
    const g = el("g", { class: "node star", transform: `translate(${s.x},${s.y})`, tabindex: "0", role: "button", "aria-label": s.title });
    const body = el("g", { class: "body" });
    body.appendChild(starGraphic(key, s.r));
    g.appendChild(body);
    g.appendChild(el("circle", { r: s.r * 0.55, fill: "transparent" }));
    bindHover(g, { x: s.x, y: s.y, r: s.r * 0.98 }, s.title);
    const go = () => openSoul(key, g);
    g.addEventListener("click", go);
    g.addEventListener("keydown", (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), go()));
    nodes.appendChild(g);
  }
  // 我
  const me = el("g", { class: "node planet", transform: `translate(${CENTER.x},${CENTER.y})`, tabindex: "0", role: "button", "aria-label": "我" });
  const body = el("g", { class: "body" });
  body.appendChild(planetGraphic(56));
  me.appendChild(body);
  bindHover(me, { x: CENTER.x, y: CENTER.y, r: 70 }, "我");
  const goSelf = () => openSelf(me);
  me.addEventListener("click", goSelf);
  me.addEventListener("keydown", (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), goSelf()));
  nodes.appendChild(me);

  const o = state.overview;
  $("homeFoot").textContent = o ? `${o.name} · ${modeName(o.mode)}` : "";
}

function modeName(m) {
  return { AWAKE: "清醒", ASLEEP: "睡眠中", WORLD_AUTOPILOT: "MC 离线" }[m] || m;
}

/** 悬停：四角取景框 + 引线 + 名称 / 数值 */
function bindHover(node, box, text) {
  const show = () => {
    const { x, y, r } = box;
    const L = r * 0.34;
    const a = x - r;
    const b = y - r;
    const c = x + r;
    const d = y + r;
    $("hoverCorners").setAttribute(
      "d",
      `M${a},${b + L}V${b}H${a + L} M${c - L},${b}H${c}V${b + L} M${a},${d - L}V${d}H${a + L} M${c - L},${d}H${c}V${d - L}`,
    );
    const toLeft = x > 1150;
    const lx1 = toLeft ? a : c;
    const ly1 = b + r * 0.35;
    const lx2 = toLeft ? a - 70 : c + 70;
    const ly2 = b - 6;
    const lead = $("hoverLead");
    lead.setAttribute("x1", lx1);
    lead.setAttribute("y1", ly1);
    lead.setAttribute("x2", lx2);
    lead.setAttribute("y2", ly2);
    const t = $("hoverText");
    t.textContent = text;
    t.setAttribute("x", toLeft ? lx2 - 8 : lx2 + 8);
    t.setAttribute("y", ly2 + 8);
    t.setAttribute("text-anchor", toLeft ? "end" : "start");
    $("hover").setAttribute("opacity", "1");
  };
  const hide = () => $("hover").setAttribute("opacity", "0");
  node.addEventListener("pointerenter", show);
  node.addEventListener("pointerleave", hide);
  node.addEventListener("focus", show);
  node.addEventListener("blur", hide);
}

async function loadOverview() {
  try {
    state.overview = await bridge.apiGet("overview");
    if (state.view === "home") renderHome();
  } catch (e) {
    toast(e.message);
  }
}

// ---------------- 转场 ----------------
/** 被点击的天体放大并飞到子页面左侧的位置，然后显出子页面。 */
async function zoomTo(node, kind) {
  $("hover").setAttribute("opacity", "0");
  const from = node.getBoundingClientRect();
  const target = { w: Math.min(220, window.innerWidth * 0.17), cx: 0, cy: window.innerHeight / 2 };
  target.cx = window.innerWidth * 0.015 + target.w / 2;
  if (window.innerWidth <= 900) target.w = 150;
  const fly = emblemSvg(kind);
  fly.classList.add("fly");
  const size = Math.max(from.width, from.height) * 1.25;
  Object.assign(fly.style, {
    position: "fixed", left: `${from.left + from.width / 2 - size / 2}px`, top: `${from.top + from.height / 2 - size / 2}px`,
    width: `${size}px`, height: `${size}px`, zIndex: 8, pointerEvents: "none", overflow: "visible",
  });
  document.body.appendChild(fly);
  const home = $("home");
  home.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 420, fill: "forwards" });
  const dx = target.cx - (from.left + from.width / 2);
  const dy = target.cy - (from.top + from.height / 2);
  const sc = target.w / size;
  await fly
    .animate(
      [
        { transform: "translate(0,0) scale(1)" },
        { transform: `translate(${dx * 0.15}px,${dy * 0.15}px) scale(${Math.max(1.6, sc * 1.6)})`, offset: 0.35 },
        { transform: `translate(${dx}px,${dy}px) scale(${sc})` },
      ],
      { duration: 820, easing: "cubic-bezier(.5,0,.2,1)", fill: "forwards" },
    )
    .finished.catch(() => {});
  home.getAnimations().forEach((a) => a.cancel());
  return fly;
}

function show(view) {
  state.view = view;
  $("home").hidden = view !== "home";
  $("soulView").hidden = view !== "soul";
  $("selfView").hidden = view !== "self";
}

async function goHome() {
  show("home");
  renderHome();
  $("home").animate([{ opacity: 0 }, { opacity: 1 }], { duration: 400 });
  loadOverview();
}

// ---------------- 本我 / 自我 / 超我 ----------------
async function openSoul(key, node) {
  if (state.busy) return;
  state.busy = true;
  try {
    const req = bridge.apiGet(`soul/${key}`);
    const fly = await zoomTo(node, key);
    const data = await req.catch((e) => (toast(e.message), null));
    fly.remove();
    if (!data) {
      show("home");
      return;
    }
    state.soul = key;
    state.soulData = data;
    $("soulTitle").textContent = data.title;
    const em = $("soulEmblem");
    em.innerHTML = "";
    em.appendChild(emblemSvg(key));
    renderSoulForm();
    show("soul");
    const sv = $("soulView");
    sv.querySelector(".scroller").classList.add("fade-in");
    requestAnimationFrame(() => drawWires("soul"));
  } finally {
    state.busy = false;
  }
}

function renderSoulForm() {
  const form = $("soulForm");
  form.innerHTML = "";
  const d = state.soulData;
  d.items.forEach((it, i) => {
    const row = document.createElement("div");
    row.className = "row" + (it.type === "list" ? " tall" : "");
    row.style.animationDelay = `${i * 40}ms`;
    const label = document.createElement("label");
    label.className = "label";
    label.htmlFor = `s_${it.key}`;
    label.innerHTML = `<i class="anchor"></i><span>${esc(it.label)}：</span>`;
    row.appendChild(label);
    const ctl = buildControl(it);
    row.appendChild(ctl);
    const extra = document.createElement("div");
    extra.className = "extra";
    if (it.hint) {
      const h = document.createElement("span");
      h.className = "help";
      h.tabIndex = 0;
      h.innerHTML = `?<span class="tip">${esc(it.hint)}</span>`;
      extra.appendChild(h);
    }
    row.appendChild(extra);
    form.appendChild(row);
  });
  form.classList.add("stagger");
}

function buildControl(it) {
  const pill = document.createElement("div");
  pill.className = "pill";
  if (it.type === "provider" || it.type === "select") {
    pill.classList.add("select");
    const sel = document.createElement("select");
    sel.id = `s_${it.key}`;
    let opts;
    if (it.type === "provider") {
      const def = state.soul === "alpha" ? "（当前默认对话模型）" : "（跟随本我 α 的模型）";
      opts = [{ v: "", t: def }, ...state.soulData.providers.map((p) => ({ v: p.id, t: p.id }))];
      if (it.value && !opts.some((o) => o.v === it.value)) opts.push({ v: it.value, t: `${it.value}（未找到）` });
    } else {
      opts = it.options.map((o) => ({ v: o, t: o }));
    }
    sel.innerHTML = opts.map((o) => `<option value="${esc(o.v)}">${esc(o.t)}</option>`).join("");
    sel.value = it.value ?? "";
    sel.addEventListener("change", () => saveSetting(it, sel.value));
    pill.appendChild(sel);
    return pill;
  }
  if (it.type === "bool") {
    pill.classList.add("toggle");
    pill.id = `s_${it.key}`;
    pill.tabIndex = 0;
    pill.setAttribute("role", "switch");
    pill.innerHTML = '<span class="knob"></span>';
    const paint = () => {
      pill.classList.toggle("on", !!it.value);
      pill.setAttribute("aria-checked", String(!!it.value));
    };
    const flip = () => {
      it.value = !it.value;
      paint();
      saveSetting(it, it.value);
    };
    pill.addEventListener("click", flip);
    pill.addEventListener("keydown", (e) => (e.key === " " || e.key === "Enter") && (e.preventDefault(), flip()));
    paint();
    return pill;
  }
  if (it.type === "list") {
    const ta = document.createElement("textarea");
    ta.className = "box";
    ta.id = `s_${it.key}`;
    ta.rows = 3;
    ta.value = it.value || "";
    ta.placeholder = "每行一个";
    debounceSave(ta, () => saveSetting(it, ta.value));
    return ta;
  }
  const input = document.createElement("input");
  input.id = `s_${it.key}`;
  if (it.type === "secret") {
    input.type = "password";
    input.placeholder = it.has_value ? "已设置（输入新的密钥即可替换）" : "未设置";
  } else {
    input.type = it.type === "int" || it.type === "float" ? "number" : "text";
    if (it.type === "int") input.step = "1";
    if (it.type === "float") input.step = "any";
    input.value = it.value ?? "";
  }
  pill.appendChild(input);
  if (it.unit) {
    const u = document.createElement("span");
    u.className = "unit";
    u.textContent = it.unit;
    pill.appendChild(u);
  }
  debounceSave(input, () => {
    if (input.value === "" && it.type !== "string") return;
    saveSetting(it, input.value, (v) => {
      if (it.type === "secret") {
        input.value = "";
        input.placeholder = "已设置（输入新的密钥即可替换）";
      } else if (document.activeElement !== input) input.value = v;
    });
  });
  input.addEventListener("blur", () => {
    if (input.value === "" && it.type !== "string" && it.type !== "secret") input.value = it.value ?? "";
  });
  return pill;
}

function debounceSave(input, commit, ms = 650) {
  let timer = null;
  const run = () => {
    clearTimeout(timer);
    timer = null;
    commit();
  };
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(run, ms); // 输入停顿后实时保存
  });
  input.addEventListener("blur", () => timer && run());
}

async function saveSetting(it, value, onSaved) {
  try {
    const res = await bridge.apiPost("settings", { key: it.key, value });
    if (it.type !== "secret") it.value = res.value;
    onSaved?.(res.value);
    flashSaved();
  } catch (e) {
    toast(e.message);
  }
}

/** 从左侧天体向每个锚点画连线 */
function drawWires(which) {
  const svg = $(which === "soul" ? "soulWires" : "selfWires");
  const view = $(which === "soul" ? "soulView" : "selfView");
  if (view.hidden) return;
  svg.innerHTML = "";
  const em = $(which === "soul" ? "soulEmblem" : "selfEmblem").getBoundingClientRect();
  const ox = em.left + em.width * 0.95;
  const oy = em.top + em.height / 2;
  const scroller = which === "soul" ? $("soulScroll") : null;
  const clip = scroller ? scroller.getBoundingClientRect() : null;
  const anchors = view.querySelectorAll(which === "soul" ? ".row .anchor" : ".self-menu:not([hidden]) .anchor");
  if (which === "self" && $("selfMenu").hidden) return;
  const n = anchors.length;
  anchors.forEach((a, i) => {
    const r = a.getBoundingClientRect();
    const ay = r.top + r.height / 2;
    if (clip && (ay < clip.top || ay > clip.bottom)) return;
    const spread = Math.min(em.height * 0.28, 14 * n);
    const sy = oy + (n > 1 ? (i / (n - 1) - 0.5) * spread : 0);
    svg.appendChild(el("line", { x1: ox, y1: sy, x2: r.left + r.width / 2, y2: ay }));
  });
}

// ---------------- 我 ----------------
async function openSelf(node) {
  if (state.busy) return;
  state.busy = true;
  try {
    const req = bridge.apiGet("self");
    const fly = await zoomTo(node, "self");
    const data = await req.catch((e) => (toast(e.message), null));
    fly.remove();
    if (!data) {
      show("home");
      return;
    }
    state.self = data;
    const em = $("selfEmblem");
    em.querySelector("svg")?.remove();
    em.appendChild(emblemSvg("self"));
    em.classList.toggle("busy", !!data.auto_busy);
    showSelfMenu();
    show("self");
    requestAnimationFrame(() => drawWires("self"));
  } finally {
    state.busy = false;
  }
}

function showSelfMenu() {
  state.section = null;
  $("selfSub").textContent = "";
  $("selfMenu").hidden = false;
  $("selfMenu").classList.remove("fade-in");
  void $("selfMenu").offsetWidth;
  $("selfMenu").classList.add("fade-in");
  $("selfScroll").hidden = true;
  requestAnimationFrame(() => drawWires("self"));
}

const SECTION_NAMES = { identity: "身份", appearance: "外貌", personality: "性格" };

function openSection(sec) {
  state.section = sec;
  $("selfSub").textContent = SECTION_NAMES[sec];
  $("selfMenu").hidden = true;
  $("selfWires").innerHTML = "";
  renderSelfForm();
  const sc = $("selfScroll");
  sc.hidden = false;
  sc.classList.remove("fade-in");
  void sc.offsetWidth;
  sc.classList.add("fade-in");
}

function selfField(f, label, kind, opts = {}) {
  const wrap = document.createElement("div");
  wrap.className = "field" + (kind === "text" ? " tall" : "") + (opts.big ? " big" : "");
  wrap.dataset.field = f;
  const lb = document.createElement("label");
  lb.htmlFor = `f_${f}`;
  lb.textContent = `${label}：`;
  wrap.appendChild(lb);
  let input;
  if (kind === "text") {
    input = document.createElement("textarea");
    input.className = "box";
  } else {
    const pill = document.createElement("div");
    pill.className = "pill";
    input = document.createElement("input");
    input.type = "text";
    pill.appendChild(input);
    wrap.appendChild(pill);
  }
  input.id = `f_${f}`;
  input.value = state.self.values[f] ?? "";
  if (opts.placeholder) input.placeholder = opts.placeholder;
  if (kind === "text") wrap.appendChild(input);
  debounceSave(input, () => saveSelf(f, input.value));
  return wrap;
}

function col(title, children) {
  const c = document.createElement("div");
  c.className = "col";
  if (title) {
    const h = document.createElement("h3");
    h.textContent = title;
    c.appendChild(h);
  }
  children.forEach((x) => c.appendChild(x));
  return c;
}

function renderSelfForm() {
  const form = $("selfForm");
  form.innerHTML = "";
  const sec = state.section;
  if (sec === "identity") {
    form.appendChild(
      col("基础信息", [
        selfField("name", "名字", "line"),
        selfField("gender", "性别", "line"),
        selfField("birthday", "生日", "line", { placeholder: "例如 3月14日" }),
        selfField("age_feel", "年龄感", "line"),
        selfField("race", "种族", "line"),
        selfField("purpose", "意义", "text", { big: true }),
      ]),
    );
    form.appendChild(
      col("设定", [
        selfField("experience", "经历", "text", { big: true }),
        selfField("self_cognition", "自我认知", "text"),
        selfField("personality", "性格", "text"),
      ]),
    );
  } else if (sec === "appearance") {
    form.appendChild(
      col("我长什么样", [
        selfField("appearance_text", "文字描述", "text", { big: true }),
        selfField("appearance_self_view", "自我认知", "text", { placeholder: "我怎么看待自己的样子" }),
      ]),
    );
    form.appendChild(col("参考图", [refBlock()]));
  } else {
    form.appendChild(
      col("我会如何表达", [selfField("tone", "口吻", "text", { big: true }), selfField("habits", "习惯", "text")]),
    );
    form.appendChild(
      col("我的性格", [
        selfField("behavior", "行为", "text", { big: true, placeholder: "Behavior：遇到事情时我会怎么做" }),
        selfField("personality", "性格", "text"),
      ]),
    );
    const note = document.createElement("p");
    note.className = "note";
    note.style.gridColumn = "1 / -1";
    note.textContent = "性格会在每次自省（复盘）时随经历循序渐进地变化，并保持自洽；复盘强度在「本我」里设置。";
    form.appendChild(note);
  }
}

function refBlock() {
  const wrap = document.createElement("div");
  const box = document.createElement("div");
  box.className = "ref";
  const img = state.self.ref_image;
  box.innerHTML = img ? `<img alt="外貌参考图" src="${img}">` : "还没有参考图";
  wrap.appendChild(box);
  const btns = document.createElement("div");
  btns.className = "ref-btns";
  const file = document.createElement("input");
  file.type = "file";
  file.accept = "image/png,image/jpeg,image/webp,image/gif";
  file.hidden = true;
  const up = document.createElement("button");
  up.className = "pill-btn";
  up.textContent = img ? "更换图片" : "上传图片";
  up.addEventListener("click", () => file.click());
  file.addEventListener("change", async () => {
    const f = file.files[0];
    if (!f) return;
    if (f.size > 5 * 1024 * 1024) return toast("图片太大（上限 5MB）");
    up.disabled = true;
    try {
      state.self = await bridge.upload("self/ref_image", f);
      renderSelfForm();
      flashSelf();
    } catch (e) {
      toast(e.message);
    } finally {
      up.disabled = false;
    }
  });
  btns.appendChild(up);
  if (img) {
    const clr = document.createElement("button");
    clr.className = "pill-btn ghost";
    clr.textContent = "删除";
    clr.addEventListener("click", async () => {
      try {
        state.self = await bridge.apiPost("self/ref_image/clear", {});
        renderSelfForm();
      } catch (e) {
        toast(e.message);
      }
    });
    btns.appendChild(clr);
  }
  btns.appendChild(file);
  wrap.appendChild(btns);
  const note = document.createElement("p");
  note.className = "note";
  note.textContent = "让 AI 自己决定外貌时，会把参考图一起交给模型（模型需支持识图）。";
  wrap.appendChild(note);
  return wrap;
}

function flashSelf() {
  flashSaved();
}

async function saveSelf(field, value) {
  try {
    await bridge.apiPost("self", { field, value });
    state.self.values[field] = value;
    flashSaved();
  } catch (e) {
    toast(e.message);
  }
}

// 让 AI 自己决定
function askAuto() {
  if ($("selfEmblem").classList.contains("busy")) return toast("我正在想，稍等一下……");
  const what = state.section ? `「${SECTION_NAMES[state.section]}」部分` : "全部（身份、外貌、性格）";
  $("confirmText").textContent = `AI 会根据自己的经历与记忆，重新决定${what}的设定，并覆盖现在的内容。`;
  $("confirm").hidden = false;
  $("confirmYes").focus();
}

async function runAuto() {
  $("confirm").hidden = true;
  const em = $("selfEmblem");
  const tip = em.querySelector(".ask-tip");
  em.classList.add("busy");
  tip.textContent = "正在思考……";
  const section = state.section || "all";
  try {
    const res = await bridge.apiPost("self/auto", { section });
    state.self = res;
    if (state.section) renderSelfForm();
    const changed = res.changed || [];
    changed.forEach((f) => document.querySelector(`.field[data-field="${f}"]`)?.classList.add("changed"));
    toast(changed.length ? `想好了，更新了 ${changed.length} 项设定。` : "想了想，还是现在这样最像我。");
    loadOverview();
  } catch (e) {
    toast(e.message, 4000);
  } finally {
    em.classList.remove("busy");
    tip.textContent = "让AI自己决定";
  }
}

// ---------------- 事件 ----------------
document.querySelectorAll("[data-back]").forEach((b) =>
  b.addEventListener("click", () => {
    if (state.view === "self" && state.section) return showSelfMenu();
    goHome();
  }),
);
document.querySelectorAll(".menu-item").forEach((b) => b.addEventListener("click", () => openSection(b.dataset.section)));
$("selfEmblem").addEventListener("click", askAuto);
$("selfEmblem").addEventListener("keydown", (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), askAuto()));
$("confirmNo").addEventListener("click", () => ($("confirm").hidden = true));
$("confirmYes").addEventListener("click", runAuto);
$("confirm").addEventListener("click", (e) => e.target === $("confirm") && ($("confirm").hidden = true));
document.addEventListener("keydown", (e) => e.key === "Escape" && ($("confirm").hidden = true));
$("soulScroll").addEventListener("scroll", () => drawWires("soul"));
window.addEventListener("resize", () => {
  drawSky();
  drawWires("soul");
  drawWires("self");
});

drawSky();
renderHome();
await bridge.ready();
await loadOverview();
setInterval(() => state.view === "home" && !document.hidden && loadOverview(), 30000);
