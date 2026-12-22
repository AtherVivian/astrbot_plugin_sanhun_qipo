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
// 星空：星星分布在一个无限远的天球上，随视角一起转动
const SKY = [];
(function buildSky() {
  const rnd = mulberry(20261220);
  for (let i = 0; i < 9000; i++) {
    const u = rnd() * 2 - 1;
    const t = rnd() * Math.PI * 2;
    const s = Math.sqrt(1 - u * u);
    const big = rnd() < 0.07;
    const tint = rnd();
    const a = big ? 0.75 + rnd() * 0.25 : 0.3 + rnd() * 0.5;
    SKY.push({
      d: [s * Math.cos(t), u, s * Math.sin(t)],
      r: big ? 0.9 + rnd() * 1.3 : 0.35 + rnd() * 0.7,
      c: tint < 0.55 ? `rgba(255,255,255,${a.toFixed(2)})` : tint < 0.85 ? `rgba(178,196,255,${a.toFixed(2)})` : `rgba(140,150,235,${a.toFixed(2)})`,
    });
  }
})();

function drawSky() {
  const c = $("sky");
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = window.innerWidth;
  const h = window.innerHeight;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) {
    c.width = Math.round(w * dpr);
    c.height = Math.round(h * dpr);
  }
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.fillStyle = "#000";
  g.fillRect(0, 0, w, h);
  const f = Math.max(w, h) * 0.75;
  const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
  const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
  for (const st of SKY) {
    const [x, y, z] = st.d;
    const x1 = x * cy + z * sy;
    const z1 = -x * sy + z * cy;
    const y2 = y * cp - z1 * sp;
    const z2 = y * sp + z1 * cp;
    if (z2 <= 0.05) continue; // 在身后
    const px = w / 2 + (x1 / z2) * f;
    const py = h / 2 + (y2 / z2) * f;
    if (px < -3 || py < -3 || px > w + 3 || py > h + 3) continue;
    g.fillStyle = st.c;
    if (st.r > 0.9) {
      g.beginPath();
      g.arc(px, py, st.r, 0, Math.PI * 2);
      g.fill();
    } else g.fillRect(px - st.r, py - st.r, st.r * 2, st.r * 2);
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

// ---------------- 主页：3D 星图 ----------------
// 每个天体都有三维坐标（以“我”为原点），用透视投影画到 1366×768 的画布上；
// 拖动旋转、滚轮缩放、松手后有惯性，闲置时缓慢自转。天体本身始终正对屏幕（公告板）。
const VIEW = { cx: 683, cy: 390 };
const cam = (window.__cam = { yaw: 0, pitch: 0, dist: 1000, vYaw: 0, vPitch: 0, dragging: false, moved: false, hovering: false, lastInput: 0 });
const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const bodies = []; // { key, kind, p:[x,y,z], r, g, label() }
const linkPairs = []; // [bodyA, bodyB]
let hovered = null;
let rafId = 0;

function pos3(x2, y2, z) {
  return [x2 - CENTER.x, y2 - CENTER.y, z];
}
const Z = { alpha: -60, beta_l: 150, beta_r: -170, 喜: 210, 怒: -230, 惧: 120, 哀: -260, 爱: 190, 恶: -120, 欲: 260 };

function project(p) {
  const [x, y, z] = p;
  const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
  const x1 = x * cy + z * sy;
  const z1 = -x * sy + z * cy;
  const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
  const y2 = y * cp - z1 * sp;
  const z2 = y * sp + z1 * cp;
  const s = cam.dist / (cam.dist + z2);
  return { x: VIEW.cx + x1 * s, y: VIEW.cy + y2 * s, s, z: z2 };
}

function buildHome() {
  ensureGradients();
  const links = $("links");
  const nodes = $("nodes");
  links.innerHTML = "";
  nodes.innerHTML = "";
  bodies.length = 0;
  linkPairs.length = 0;
  links.setAttribute("class", "links");

  const me = { key: "me", kind: "planet", p: [0, 0, 0], r: 70, label: () => "我" };
  const g = el("g", { class: "node planet", tabindex: "0", role: "button", "aria-label": "我" });
  const body = el("g", { class: "body" });
  body.appendChild(planetGraphic(56));
  g.appendChild(body);
  me.g = g;
  bindNode(g, me, () => openSelf(g));
  bodies.push(me);

  const stars = {};
  for (const [key, s] of Object.entries(STARS)) {
    const b = { key, kind: "star", p: pos3(s.x, s.y, Z[key]), r: s.r * 0.98, label: () => s.title };
    const n = el("g", { class: "node star", tabindex: "0", role: "button", "aria-label": s.title });
    const bd = el("g", { class: "body" });
    bd.appendChild(starGraphic(key, s.r));
    n.appendChild(bd);
    n.appendChild(el("circle", { r: s.r * 0.55, fill: "transparent" }));
    b.g = n;
    bindNode(n, b, () => openSoul(key, n));
    bodies.push(b);
    stars[key] = b;
    linkPairs.push([me, b, 58, s.r * 0.25]);
  }
  for (const [name, w] of Object.entries(WISPS)) {
    const b = { key: name, kind: "wisp", p: pos3(w.x, w.y, Z[name]), r: 38, label: () => `${name}：${Math.round(emoValue(name))}` };
    const n = el("g", { class: "node wisp", tabindex: "0" });
    const bd = el("g", { class: "body" });
    bd.appendChild(wispGraphic(name, 1.15));
    n.appendChild(bd);
    n.appendChild(el("rect", { x: -32, y: -34, width: 64, height: 66, fill: "transparent" }));
    b.g = n;
    b.bodyEl = bd;
    bindNode(n, b, null);
    bodies.push(b);
    linkPairs.push([me, b, 58, 26]);
  }
  linkPairs.push([stars.alpha, stars.beta_l, 40, 34], [stars.alpha, stars.beta_r, 40, 34], [stars.beta_l, stars.beta_r, 34, 34]);
  for (const pair of linkPairs) {
    pair.line = el("line");
    links.appendChild(pair.line);
  }
  bodies.forEach((b) => nodes.appendChild(b.g));
  refreshValues();
  frame3d();
}

function emoValue(name) {
  const e = (state.overview?.emotions || []).find((x) => x.name === name);
  return e ? e.value : 0;
}

function refreshValues() {
  for (const b of bodies) {
    if (b.kind !== "wisp") continue;
    const v = Math.max(0, Math.min(100, emoValue(b.key)));
    b.bodyEl.setAttribute("opacity", (0.14 + (0.86 * v) / 100).toFixed(2));
    b.g.setAttribute("aria-label", b.label());
  }
  if (hovered) showHover(hovered);
  const o = state.overview;
  $("homeFoot").textContent = (o ? `${o.name} · ${modeName(o.mode)} · ` : "") + "拖动旋转 · 滚轮缩放 · 双击空白处复位";
}

/** 画一帧：投影所有天体与连线，并按远近排序 */
function frame3d() {
  for (const b of bodies) {
    b.q = project(b.p);
    const fade = Math.max(0.35, Math.min(1, 1.15 - b.q.z / 900));
    b.g.setAttribute("transform", `translate(${b.q.x.toFixed(1)},${b.q.y.toFixed(1)}) scale(${b.q.s.toFixed(3)})`);
    b.g.style.opacity = fade.toFixed(2);
  }
  for (const pair of linkPairs) {
    const [a, b, ca, cb] = pair;
    const dx = b.q.x - a.q.x;
    const dy = b.q.y - a.q.y;
    const len = Math.hypot(dx, dy) || 1;
    const ka = Math.min(0.45, (ca * a.q.s) / len);
    const kb = Math.min(0.45, (cb * b.q.s) / len);
    const ln = pair.line;
    ln.setAttribute("x1", (a.q.x + dx * ka).toFixed(1));
    ln.setAttribute("y1", (a.q.y + dy * ka).toFixed(1));
    ln.setAttribute("x2", (b.q.x - dx * kb).toFixed(1));
    ln.setAttribute("y2", (b.q.y - dy * kb).toFixed(1));
    ln.style.opacity = Math.max(0.25, Math.min(0.8, 0.9 - (a.q.z + b.q.z) / 1800)).toFixed(2);
  }
  // 远的先画，近的后画
  const order = [...bodies].sort((a, b) => b.q.z - a.q.z);
  const nodes = $("nodes");
  if (order.some((b, i) => nodes.children[i] !== b.g)) order.forEach((b) => nodes.appendChild(b.g));
  if (hovered) showHover(hovered);
  drawSky();
}

function tick() {
  rafId = 0;
  if (state.view !== "home" || document.hidden) return;
  let moving = false;
  if (!cam.dragging) {
    if (Math.abs(cam.vYaw) > 0.00005 || Math.abs(cam.vPitch) > 0.00005) {
      cam.yaw += cam.vYaw;
      cam.pitch = clampPitch(cam.pitch + cam.vPitch);
      cam.vYaw *= 0.94;
      cam.vPitch *= 0.94;
      moving = true;
    } else if (!REDUCED && !cam.hovering && performance.now() - cam.lastInput > 2500) {
      cam.yaw += 0.0012; // 闲置时缓慢自转
      moving = true;
    }
  }
  if (moving) frame3d();
  rafId = requestAnimationFrame(tick);
}
function startLoop() {
  if (!rafId) rafId = requestAnimationFrame(tick);
}
function clampPitch(p) {
  return Math.max(-1.2, Math.min(1.2, p));
}

function renderHome() {
  if (!bodies.length) buildHome();
  else {
    refreshValues();
    frame3d();
  }
  startLoop();
}

function modeName(m) {
  return { AWAKE: "清醒", ASLEEP: "睡眠中", WORLD_AUTOPILOT: "MC 离线" }[m] || m;
}

/** 悬停：四角取景框 + 引线 + 名称 / 数值（跟随天体移动） */
function showHover(b) {
  const r = b.r * b.q.s;
  const { x, y } = b.q;
  const L = r * 0.34;
  const a = x - r, t = y - r, c = x + r, d = y + r;
  $("hoverCorners").setAttribute(
    "d",
    `M${a},${t + L}V${t}H${a + L} M${c - L},${t}H${c}V${t + L} M${a},${d - L}V${d}H${a + L} M${c - L},${d}H${c}V${d - L}`,
  );
  const toLeft = x > 1150;
  const lx1 = toLeft ? a : c;
  const ly1 = t + r * 0.35;
  const lx2 = toLeft ? a - 70 : c + 70;
  const ly2 = t - 6;
  const lead = $("hoverLead");
  lead.setAttribute("x1", lx1);
  lead.setAttribute("y1", ly1);
  lead.setAttribute("x2", lx2);
  lead.setAttribute("y2", ly2);
  const tx = $("hoverText");
  tx.textContent = b.label();
  tx.setAttribute("x", toLeft ? lx2 - 8 : lx2 + 8);
  tx.setAttribute("y", ly2 + 8);
  tx.setAttribute("text-anchor", toLeft ? "end" : "start");
  $("hover").setAttribute("opacity", "1");
}

function bindNode(node, b, go) {
  const enter = () => {
    hovered = b;
    cam.hovering = true;
    showHover(b);
  };
  const leave = () => {
    if (hovered === b) hovered = null;
    cam.hovering = false;
    $("hover").setAttribute("opacity", "0");
  };
  node.addEventListener("pointerenter", () => !cam.dragging && enter());
  node.addEventListener("pointerleave", leave);
  node.addEventListener("focus", enter);
  node.addEventListener("blur", leave);
  if (go) {
    node.addEventListener("click", () => {
      if (cam.moved) return; // 刚刚是在拖动旋转，不算点击
      go();
    });
    node.addEventListener("keydown", (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), go()));
  }
}

// 拖动旋转 / 滚轮缩放 / 方向键
function bindOrbit() {
  const map = $("map");
  let last = null;
  let start = null;
  map.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    start = last = { x: e.clientX, y: e.clientY, t: performance.now() };
    cam.moved = false;
    cam.vYaw = cam.vPitch = 0;
  });
  map.addEventListener("pointermove", (e) => {
    if (!start) return;
    if (!cam.dragging) {
      if (Math.hypot(e.clientX - start.x, e.clientY - start.y) < 5) return;
      cam.dragging = true;
      cam.moved = true;
      map.setPointerCapture(e.pointerId);
      map.classList.add("grabbing");
      $("hover").setAttribute("opacity", "0");
      hovered = null;
    }
    const now = performance.now();
    const dx = e.clientX - last.x;
    const dy = e.clientY - last.y;
    const k = 0.006;
    cam.yaw += dx * k;
    cam.pitch = clampPitch(cam.pitch + dy * k);
    const dt = Math.max(8, now - last.t);
    cam.vYaw = ((dx * k) / dt) * 16;
    cam.vPitch = ((dy * k) / dt) * 16;
    last = { x: e.clientX, y: e.clientY, t: now };
    cam.lastInput = now;
    frame3d();
  });
  const end = () => {
    if (!start) return;
    start = null;
    cam.dragging = false;
    cam.lastInput = performance.now();
    map.classList.remove("grabbing");
    if (performance.now() - last.t > 80) cam.vYaw = cam.vPitch = 0;
    setTimeout(() => (cam.moved = false), 0); // 让紧随其后的 click 先看到 moved
  };
  map.addEventListener("pointerup", end);
  map.addEventListener("pointercancel", end);
  map.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      cam.dist = Math.max(520, Math.min(2200, cam.dist * Math.exp(e.deltaY * 0.0012)));
      cam.lastInput = performance.now();
      frame3d();
    },
    { passive: false },
  );
  map.addEventListener("dblclick", (e) => {
    if (e.target.closest(".node")) return;
    resetView();
  });
  document.addEventListener("keydown", (e) => {
    if (state.view !== "home" || !$("confirm").hidden) return;
    const step = 0.08;
    const k = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
    if (!k) return;
    e.preventDefault();
    cam.yaw += k[0];
    cam.pitch = clampPitch(cam.pitch + k[1]);
    cam.lastInput = performance.now();
    frame3d();
  });
}

function resetView() {
  const from = { yaw: cam.yaw, pitch: cam.pitch, dist: cam.dist };
  const to = { yaw: Math.round(from.yaw / (2 * Math.PI)) * 2 * Math.PI, pitch: 0, dist: 1000 };
  const t0 = performance.now();
  cam.vYaw = cam.vPitch = 0;
  const step = (now) => {
    const k = Math.min(1, (now - t0) / 600);
    const e = 1 - Math.pow(1 - k, 3);
    cam.yaw = from.yaw + (to.yaw - from.yaw) * e;
    cam.pitch = from.pitch + (to.pitch - from.pitch) * e;
    cam.dist = from.dist + (to.dist - from.dist) * e;
    cam.lastInput = now;
    frame3d();
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

async function loadOverview() {
  try {
    state.overview = await bridge.apiGet("overview");
    renderMind();
    if (state.view === "home") renderHome();
  } catch (e) {
    toast(e.message);
  }
}

// ---------------- 右侧：当前念头 + 七魄雷达图 ----------------
const SOUL_TAG = {
  alpha: { name: "本我 α", color: "#e9dccf" },
  beta_l: { name: "自我 βL", color: "#e7dca8" },
  beta_r: { name: "超我 βR", color: "#e3b8c8" },
};
const RADAR_R = 112;
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const radar = { built: false, shape: null, base: null, dots: [], vals: [], cur: null };

function ago(sec) {
  if (sec < 60) return "刚刚";
  if (sec < 3600) return `${Math.floor(sec / 60)} 分钟前`;
  if (sec < 86400) return `${Math.floor(sec / 3600)} 小时前`;
  return `${Math.floor(sec / 86400)} 天前`;
}

function renderThought() {
  const o = state.overview || {};
  const t = o.thought;
  const p = $("thoughtText");
  const meta = $("thoughtMeta");
  if (!t || !t.text) {
    p.className = "empty";
    p.textContent = "还没有念头。和 TA 聊聊天，念头就会冒出来。";
    meta.innerHTML = "";
  } else {
    const tag = SOUL_TAG[t.source] || { name: t.source || "", color: "#ccc" };
    const key = `${t.at}|${t.text}`;
    if (p.dataset.key !== key) {
      p.dataset.key = key;
      p.className = "";
      typeOut(p, t.text, !!radar.thoughtShown);
      radar.thoughtShown = true;
    }
    const when = ago(Math.max(0, (o.now || Date.now() / 1000) - (t.at || 0)));
    meta.innerHTML = `<span class="who" style="color:${tag.color}">${esc(tag.name)}</span><span>${esc(t.context || "")}</span><span>· ${when}</span>`;
  }
  $("thoughtTrail").innerHTML = (o.thoughts || [])
    .slice(0, 2)
    .map((x) => `<li title="${esc(x.text)}">${esc(x.text)}</li>`)
    .join("");
}

/** 念头逐字浮现（首次载入直接显示） */
function typeOut(p, text, animate) {
  clearInterval(typeOut._t);
  if (!animate || reduceMotion) {
    p.textContent = text;
    return;
  }
  let i = 0;
  p.innerHTML = '<span></span><i class="caret"></i>';
  const span = p.firstChild;
  typeOut._t = setInterval(() => {
    i += 1;
    span.textContent = text.slice(0, i);
    if (i >= text.length) {
      clearInterval(typeOut._t);
      setTimeout(() => p.querySelector(".caret")?.remove(), 1200);
    }
  }, 55);
}

function radarPoint(i, v) {
  const a = -Math.PI / 2 + (i * 2 * Math.PI) / EMOTION_ORDER.length;
  const r = (RADAR_R * Math.max(0, Math.min(100, v))) / 100;
  return [r * Math.cos(a), r * Math.sin(a)];
}
const EMOTION_ORDER = ["喜", "怒", "哀", "惧", "爱", "恶", "欲"];
const poly = (vals) => vals.map((v, i) => radarPoint(i, v).map((n) => n.toFixed(1)).join(",")).join(" ");

function buildRadar() {
  const svg = $("radar");
  const defs = el("defs");
  defs.innerHTML = `<radialGradient id="radarFill" cx="50%" cy="50%" r="60%">
      <stop offset="0" stop-color="#b48cff" stop-opacity="0.55"/>
      <stop offset="1" stop-color="#5a3aa8" stop-opacity="0.28"/></radialGradient>`;
  svg.appendChild(defs);
  for (const lv of [25, 50, 75, 100]) svg.appendChild(el("polygon", { class: "grid", points: poly(EMOTION_ORDER.map(() => lv)) }));
  EMOTION_ORDER.forEach((name, i) => {
    const [x, y] = radarPoint(i, 100);
    svg.appendChild(el("line", { class: "axis", x1: 0, y1: 0, x2: x.toFixed(1), y2: y.toFixed(1) }));
  });
  radar.base = el("polygon", { class: "base" });
  radar.shape = el("polygon", { class: "shape" });
  svg.append(radar.base, radar.shape);
  EMOTION_ORDER.forEach((name, i) => {
    const dot = el("circle", { r: 4.2, fill: WISPS[name].c[0], stroke: "#fff", "stroke-width": 1 });
    svg.appendChild(dot);
    const [lx, ly] = radarPoint(i, 122);
    const lbl = el("text", { class: "lbl", x: lx.toFixed(1), y: (ly - 6).toFixed(1) });
    lbl.textContent = name;
    const val = el("text", { class: "val", x: lx.toFixed(1), y: (ly + 11).toFixed(1) });
    svg.append(lbl, val);
    radar.dots.push(dot);
    radar.vals.push(val);
  });
  radar.built = true;
}

function drawRadar(vals) {
  radar.shape.setAttribute("points", poly(vals));
  vals.forEach((v, i) => {
    const [x, y] = radarPoint(i, v);
    radar.dots[i].setAttribute("cx", x.toFixed(1));
    radar.dots[i].setAttribute("cy", y.toFixed(1));
    radar.vals[i].textContent = Math.round(v);
  });
}

function renderRadar() {
  if (!radar.built) buildRadar();
  const emos = state.overview?.emotions || [];
  const pick = (k) => EMOTION_ORDER.map((n) => Number(emos.find((e) => e.name === n)?.[k] ?? 0));
  const target = pick("value");
  radar.base.setAttribute("points", poly(pick("baseline")));
  $("radar").setAttribute("aria-label", "七魄雷达图：" + EMOTION_ORDER.map((n, i) => `${n}${Math.round(target[i])}`).join("，"));
  const from = radar.cur || target.map(() => 0);
  radar.cur = target;
  if (reduceMotion) return drawRadar(target);
  const t0 = performance.now();
  const step = (now) => {
    const k = Math.min(1, (now - t0) / 700);
    const e = 1 - Math.pow(1 - k, 3);
    drawRadar(from.map((v, i) => v + (target[i] - v) * e));
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function fmtTokens(n) {
  if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M";
  if (n >= 1000) return (n / 1000).toFixed(n >= 1e5 ? 0 : 1) + "k";
  return String(n);
}
function ctxColor(r) {
  return r >= 0.85 ? "linear-gradient(90deg,#e0567a,#ff7a6b)" : r >= 0.6 ? "linear-gradient(90deg,#c99a4a,#f0c86b)" : "linear-gradient(90deg,#7b5ad8,#c3a6ff)";
}

/** 上下文占用：最近对话的会话在最上面，其余会话用细条列在下面 */
function renderContext() {
  const o = state.overview || {};
  const list = o.context || [];
  const box = $("ctx");
  if (!list.length) {
    box.innerHTML = '<div class="empty">还没有记录。下一次对话结束后就会显示。</div>';
    return;
  }
  const now = o.now || Date.now() / 1000;
  const pct = (s) => Math.min(1, s.limit ? s.used / s.limit : 0);
  const m = list[0];
  const r = pct(m);
  box.innerHTML = `<div class="ctx-main" title="${esc(m.session)}">
      <div class="nums"><b>${fmtTokens(m.used)} / ${fmtTokens(m.limit)}</b><span>${Math.round(r * 100)}%</span></div>
      <div class="ctx-bar"><i style="width:${(r * 100).toFixed(1)}%;background:${ctxColor(r)}"></i></div>
      <div class="sub"><span>${esc(m.session)}</span><span>${esc(m.model || "")} · ${ago(Math.max(0, now - m.at))}</span></div>
    </div>` +
    (list.length > 1
      ? `<div class="ctx-more">${list
          .slice(1, 3)
          .map((s) => {
            const k = pct(s);
            return `<div class="row2" title="${esc(s.session)}：${s.used} / ${s.limit} tokens"><span>${esc(s.session)}</span>
              <div class="ctx-bar"><i style="width:${(k * 100).toFixed(1)}%;background:${ctxColor(k)}"></i></div><span>${Math.round(k * 100)}%</span></div>`;
          })
          .join("")}</div>`
      : "");
}

function renderMind() {
  renderThought();
  renderRadar();
  renderContext();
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

bindOrbit();
document.addEventListener("visibilitychange", () => !document.hidden && state.view === "home" && startLoop());
renderHome();
await bridge.ready();
await loadOverview();
setInterval(() => state.view === "home" && !document.hidden && loadOverview(), 10000);
