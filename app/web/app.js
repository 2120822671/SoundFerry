const API = {
  async get(path) {
    const r = await fetch(path);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`);
    return r.json();
  },
  async post(path, body) {
    const r = await fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`);
    return r.json();
  },
  async del(path) {
    const r = await fetch(path, { method: "DELETE" });
    return r.json().catch(() => ({}));
  },
};

const state = {
  formats: [], copyPairs: {}, selectedFormat: "m4a", selectedCodec: "",
  selectedTrack: null, probe: null, tasks: [], nodes: new Map(), polling: null,
};

const el = (id) => document.getElementById(id);

/* 操作图标（线性 SVG，统一 24 视窗，跟随文字色） */
const ICONS = {
  play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.2v13.6c0 .8.9 1.3 1.6.9l11-6.8c.7-.4.7-1.4 0-1.8l-11-6.8c-.7-.4-1.6.1-1.6.9z" transform="translate(-3.2 0)"/></svg>',
  folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7.5a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  download: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5v11"/><path d="M7.5 10.5 12 15l4.5-4.5"/><path d="M4.5 19.5h15"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16"/><path d="M9 7V4.5h6V7"/><path d="M6.5 7l.9 12.2a1.6 1.6 0 0 0 1.6 1.5h6a1.6 1.6 0 0 0 1.6-1.5L18 7"/><path d="M10 11v6M14 11v6"/></svg>',
  x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
};
const fmtDur = (s) => {
  s = Math.round(s || 0);
  if (!s) return "--:--";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(ss).padStart(2, "0");
};
const fmtSize = (b) => {
  if (!b) return "";
  const u = ["B", "KB", "MB", "GB"];
  let i = 0, n = b;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return n.toFixed(n >= 100 ? 0 : 1) + " " + u[i];
};
const normCodec = (c) => {
  c = (c || "").toLowerCase();
  const map = { aac: "aac", mp3: "mp3", mp2: "mp3", opus: "opus", vorbis: "vorbis", flac: "flac",
    alac: "alac", ac3: "ac3", eac3: "eac3", dts: "dts", truehd: "truehd", wma: "wma", wmav2: "wma" };
  for (const k in map) if (c.includes(k)) return map[k];
  if (c.includes("pcm")) return "pcm";
  return c || "unknown";
};

/* 与后端 formats.make_plan 同源的判定逻辑，用于即时给格式打「无损/有损」标签 */
function calcMode(codec, fmt) {
  codec = normCodec(codec);
  if ((state.copyPairs[fmt] || []).includes(codec)) return "copy";
  if (codec === "flac" && fmt === "flac") return "copy";
  if (fmt === "wav" || fmt === "flac") return "wrap";
  return "encode";
}
const modeText = (m) => ({ copy: "无损直取", wrap: "无损封装", encode: "有损转码" }[m] || "");

function toast(msg, type) {
  const t = document.createElement("div");
  t.className = "toast " + (type || "");
  t.textContent = msg;
  el("toastWrap").appendChild(t);
  setTimeout(() => { t.style.opacity = "0"; t.style.transition = "opacity .3s"; }, 2600);
  setTimeout(() => t.remove(), 3100);
}

/* ---------------- 初始化 ---------------- */
async function init() {
  try {
    const f = await API.get("/api/formats");
    state.formats = f.formats;
    state.copyPairs = f.copy_pairs || {};
  } catch (e) { toast("加载失败：" + e.message, "err"); }

  bindEvents();
  loadSettings(true);
  poll();
  state.polling = setInterval(poll, 900);
}

function bindEvents() {
  el("btnProbe").addEventListener("click", doProbe);
  el("urlInput").addEventListener("keydown", (e) => { if (e.key === "Enter") doProbe(); });
  el("urlInput").addEventListener("paste", () => setTimeout(() => {
    const v = el("urlInput").value.trim();
    if (/^(https?:\/\/|www\.)/i.test(v)) doProbe();
  }, 120));
  el("btnExtract").addEventListener("click", doExtract);
  el("btnOpenOut").addEventListener("click", () => openOutput());
  el("btnOpenOut2").addEventListener("click", () => openOutput());

  el("btnHistory").addEventListener("click", openHistory);
  el("btnHistoryClose").addEventListener("click", () => el("historyMask").classList.add("hidden"));
  el("historyMask").addEventListener("click", (e) => { if (e.target.id === "historyMask") el("historyMask").classList.add("hidden"); });
  el("btnClearHistory").addEventListener("click", async () => {
    await API.del("/api/history"); toast("历史已清空", "ok"); openHistory();
  });

  el("btnSettings").addEventListener("click", openSettings);
  el("btnSettingsClose").addEventListener("click", () => el("settingsMask").classList.add("hidden"));
  el("settingsMask").addEventListener("click", (e) => { if (e.target.id === "settingsMask") el("settingsMask").classList.add("hidden"); });
  el("btnSaveSettings").addEventListener("click", saveSettings);
  el("btnUpdateYtdlp").addEventListener("click", updateYtdlp);
  el("btnPickCookie").addEventListener("click", pickCookieFile);

  el("taskList").addEventListener("click", onTaskAction);
  el("historyList").addEventListener("click", onHistoryAction);
}

/* ---------------- 解析 ---------------- */
async function doProbe() {
  const url = el("urlInput").value.trim();
  if (!url) { toast("先粘贴一个视频链接", "err"); return; }
  const btn = el("btnProbe");
  btn.disabled = true;
  btn.querySelector("span").textContent = "解析中";
  el("inputBox").classList.add("loading");
  try {
    const data = await API.post("/api/probe", { url });
    state.probe = data;
    state.selectedCodec = data.source_codec;
    state.selectedTrack = data.tracks[0];
    renderProbe();
    el("probeCard").classList.remove("hidden");
    el("probeCard").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (e) {
    toast(e.message, "err");
  } finally {
    btn.disabled = false;
    btn.querySelector("span").textContent = "解析";
    el("inputBox").classList.remove("loading");
  }
}

function renderProbe() {
  const p = state.probe;
  if (!p) return;
  el("probeTitle").textContent = p.title;
  const thumb = el("probeThumb");
  thumb.classList.toggle("has-img", !!p.thumbnail);
  if (p.thumbnail) thumb.style.backgroundImage = `url("${p.thumbnail}")`;
  else thumb.style.backgroundImage = "linear-gradient(135deg,#D1FAE5,#CCFBF1)";

  const meta = [];
  if (p.uploader) meta.push(`<span>${escapeHtml(p.uploader)}</span>`);
  if (p.duration) meta.push(`<span>${fmtDur(p.duration)}</span>`);
  meta.push(`<span class="pill codec">${(p.source_codec || "?").toUpperCase()}</span>`);
  if (p.lossless_hint) meta.push(`<span class="pill">${escapeHtml(p.lossless_hint)}</span>`);
  el("probeMetaRow").innerHTML = meta.join("");

  // 音轨
  const trackField = el("trackField");
  const trackList = el("trackList");
  if (p.tracks && p.tracks.length > 1) {
    trackField.style.display = "";
    trackList.innerHTML = p.tracks.slice(0, 6).map((t, i) => `
      <div class="track-chip ${i === 0 ? "active" : ""}" data-idx="${i}">
        ${(t.codec || "").toUpperCase()}${t.abr ? " · " + t.abr + "k" : ""}${t.asr ? " · " + (t.asr / 1000).toFixed(1) + "kHz" : ""}${t.language ? " · " + t.language : ""}
      </div>`).join("");
    trackList.querySelectorAll(".track-chip").forEach((node) => {
      node.addEventListener("click", () => {
        trackList.querySelectorAll(".track-chip").forEach((n) => n.classList.remove("active"));
        node.classList.add("active");
        state.selectedTrack = p.tracks[Number(node.dataset.idx)];
        state.selectedCodec = state.selectedTrack.codec;
        state.selectedFormat = state.probe.recommend || "m4a";
        renderFormats();
      });
    });
  } else {
    trackField.style.display = "none";
  }

  state.selectedFormat = p.recommend || "m4a";
  renderFormats();
}

function renderFormats() {
  const codec = state.selectedCodec;
  const grid = el("fmtGrid");
  grid.innerHTML = state.formats.map((f) => {
    const mode = calcMode(codec, f.id);
    const rec = f.id === state.probe?.recommend && mode !== "encode";
    return `<div class="fmt-item ${f.id === state.selectedFormat ? "active" : ""} ${rec ? "recommend" : ""}" data-fmt="${f.id}">
      <div class="fmt-name">${f.label}</div>
      <div class="fmt-desc">${f.desc}</div>
      <span class="fmt-badge ${mode}">${modeText(mode)}</span>
    </div>`;
  }).join("");
  grid.querySelectorAll(".fmt-item").forEach((node) => {
    node.addEventListener("click", () => {
      state.selectedFormat = node.dataset.fmt;
      renderFormats();
    });
  });
  updateWarn();
}

function updateWarn() {
  const codec = normCodec(state.selectedCodec);
  const fmt = state.formats.find((f) => f.id === state.selectedFormat);
  const mode = calcMode(codec, fmt?.id);
  const warn = el("probeWarn");
  if (mode === "encode") {
    warn.classList.remove("hidden");
    warn.innerHTML = `源音轨为 <b>${codec.toUpperCase()}</b>，输出 <b>${fmt.label}</b> 需要重新编码，会有二次压缩损失。
      ${state.probe?.recommend ? `建议改用 <b>${(state.formats.find(f => f.id === state.probe.recommend) || {}).label}</b> 直取（0 损失）。` : ""}`;
  } else {
    warn.classList.add("hidden");
  }
  const hint = el("extractHint");
  hint.textContent = mode === "copy" ? "音频包原样搬出，未解码、未重编码"
    : mode === "wrap" ? "解码后无损封装，不引入二次损失"
    : "有损转码输出";
}

/* ---------------- 创建任务 ---------------- */
async function doExtract() {
  if (!state.probe) { toast("先解析一个链接", "err"); return; }
  const btn = el("btnExtract");
  btn.disabled = true;
  try {
    const t = await API.post("/api/tasks", {
      url: state.probe.webpage_url || el("urlInput").value.trim(),
      format: state.selectedFormat,
      format_id: state.selectedTrack?.format_id || null,
      meta: state.probe,
    });
    toast("已加入队列", "ok");
    poll();
  } catch (e) { toast(e.message, "err"); }
  finally { btn.disabled = false; }
}

/* ---------------- 任务列表 ---------------- */
async function poll() {
  try {
    const data = await API.get("/api/tasks");
    state.tasks = data.tasks || [];
    renderTasks();
  } catch (e) { /* 静默 */ }
}

function renderTasks() {
  const list = el("taskList");
  const empty = el("taskEmpty");
  el("taskCount").textContent = state.tasks.length ? `${state.tasks.filter(t => t.status === "done").length}/${state.tasks.length} 完成` : "";
  empty.classList.toggle("hidden", state.tasks.length > 0);

  for (const t of state.tasks) {
    let node = state.nodes.get(t.id);
    if (!node) {
      node = buildTaskNode(t);
      list.prepend(node);
      state.nodes.set(t.id, node);
    }
    updateTaskNode(node, t);
  }
  // 移除已被删除的任务
  for (const [id, node] of state.nodes) {
    if (!state.tasks.find((t) => t.id === id)) { node.remove(); state.nodes.delete(id); }
  }
}

function buildTaskNode(t) {
  const node = document.createElement("article");
  node.className = "task";
  node.dataset.id = t.id;
  node.innerHTML = `
    <div class="task-top">
      <div class="task-title"></div>
      <span class="status-pill"></span>
    </div>
    <div class="bar"><div class="bar-fill"></div></div>
    <div class="task-sub"></div>
    <div class="task-actions"></div>`;
  return node;
}

function updateTaskNode(node, t) {
  node.querySelector(".task-title").textContent = t.title || "未命名";
  const pill = node.querySelector(".status-pill");
  pill.className = "status-pill " + t.status;
  pill.textContent = ({ queued: "排队中", parsing: "解析中", downloading: "下载中", extracting: "提取中",
    verifying: "校验中", done: "完成", error: "失败", canceled: "已取消" }[t.status] || t.status);

  const fill = node.querySelector(".bar-fill");
  fill.style.width = (t.percent || 0) + "%";
  fill.classList.toggle("done", t.status === "done");

  const sub = [];
  if (t.status === "downloading") {
    sub.push(`<span>${t.stage || ""}</span>`);
    if (t.speed) sub.push(`<span>${(t.speed / 1048576).toFixed(1)} MB/s</span>`);
    if (t.eta) sub.push(`<span>剩余 ${fmtDur(t.eta)}</span>`);
  } else if (t.status === "done") {
    const f = state.formats.find((x) => x.id === t.format);
    sub.push(`<span>${t.filename}</span>`);
    if (t.size) sub.push(`<span>${fmtSize(t.size)}</span>`);
    if (t.source_codec) sub.push(`<span>${t.source_codec.toUpperCase()} → ${t.format.toUpperCase()}</span>`);
    if (t.verified === true) sub.push(`<span class="ok-text">✓ ${t.verify_text || "无损校验通过"}</span>`);
    else if (t.verified === false) sub.push(`<span class="bad-text">⚠ ${t.verify_text || "校验异常"}</span>`);
    else if (t.verify_text) sub.push(`<span>${t.verify_text}</span>`);
  } else if (t.status === "error") {
    sub.push(`<span class="bad-text">${t.error}</span>`);
  } else if (t.status === "extracting" || t.status === "verifying" || t.status === "parsing") {
    sub.push(`<span>${t.stage || ""}</span>`);
    if (t.plan_mode) sub.push(`<span>${modeText(t.plan_mode)}</span>`);
  }
  node.querySelector(".task-sub").innerHTML = sub.join("");

  const actions = node.querySelector(".task-actions");
  if (t.status === "done") {
    actions.innerHTML = `
      <button class="play-btn" data-act="play" title="试听">
        <span class="play-circle">${ICONS.play}</span><span>试听</span>
      </button>
      <span class="act-divider"></span>
      ${iconBtn("folder", "打开所在文件夹", ICONS.folder)}
      ${iconBtn("download", "下载文件", ICONS.download)}
      ${iconBtn("remove", "从列表移除", ICONS.trash, "danger")}`;
    actions.style.display = "";
  } else if (t.status === "error" || t.status === "canceled") {
    actions.innerHTML = `<button class="ghost-act danger" data-act="remove">${ICONS.trash}<span>移除</span></button>`;
    actions.style.display = "";
  } else {
    actions.innerHTML = `<button class="ghost-act" data-act="cancel">${ICONS.x}<span>取消</span></button>`;
    actions.style.display = "";
  }
}

function iconBtn(act, title, svg, cls) {
  return `<button class="act-btn${cls ? " " + cls : ""}" data-act="${act}" title="${title}" aria-label="${title}">${svg}</button>`;
}

async function onTaskAction(e) {
  const btn = e.target.closest("[data-act]");
  if (!btn || !btn.closest(".task-actions")) return;
  const task = btn.closest(".task");
  const id = task.dataset.id;
  const act = btn.dataset.act;
  if (act === "folder") {
    try { await API.post("/api/open", { task_id: id }); } catch (err) { toast(err.message, "err"); }
  } else if (act === "play") {
    window.open(`/api/file/${id}`, "_blank");
  } else if (act === "download") {
    window.location.href = `/api/file/${id}?download=1`;
  } else if (act === "cancel") {
    await API.post(`/api/tasks/${id}/cancel`, {});
    toast("已取消", "ok"); poll();
  } else if (act === "remove") {
    await API.del(`/api/tasks/${id}`);
    poll();
  }
}

/* ---------------- 历史 ---------------- */
async function openHistory() {
  el("historyMask").classList.remove("hidden");
  const box = el("historyList");
  box.innerHTML = `<div class="empty">加载中…</div>`;
  try {
    const data = await API.get("/api/history?limit=40");
    if (!data.history.length) { box.innerHTML = `<div class="empty">还没有历史记录</div>`; return; }
    box.innerHTML = data.history.map((h) => `
      <div class="h-item" data-id="${h.id}">
        <h4>${escapeHtml(h.title || "未命名")}</h4>
        <div class="h-sub">
          <span>${h.created_at || ""}</span>
          <span>${(h.format || "").toUpperCase()}${h.size ? " · " + fmtSize(h.size) : ""}</span>
          <span>${h.plan_mode === "copy" ? "无损直取" : h.plan_mode === "wrap" ? "无损封装" : h.plan_mode === "encode" ? "有损转码" : ""}</span>
          <span>${h.status === "done" ? (h.exists ? "文件在" : "文件已移动") : "未完成"}</span>
        </div>
        <div class="h-actions">
          ${h.exists ? `<button class="play-btn" data-act="play" title="试听"><span class="play-circle">${ICONS.play}</span><span>试听</span></button>
          ${iconBtn("download", "下载文件", ICONS.download)}
          ${iconBtn("folder", "打开所在文件夹", ICONS.folder)}` : ""}
        </div>
      </div>`).join("");
  } catch (e) { box.innerHTML = `<div class="empty">${e.message}</div>`; }
}

async function onHistoryAction(e) {
  const btn = e.target.closest("[data-act]");
  if (!btn || !btn.closest(".h-item")) return;
  const id = btn.closest(".h-item").dataset.id;
  const act = btn.dataset.act;
  if (act === "play") window.open(`/api/file/${id}`, "_blank");
  else if (act === "download") window.location.href = `/api/file/${id}?download=1`;
  else if (act === "folder") { try { await API.post("/api/open", { task_id: id }); } catch (err) { toast(err.message, "err"); } }
}

/* ---------------- 设置 ---------------- */
async function loadSettings(silent) {
  try {
    const s = await API.get("/api/settings");
    el("setOutput").value = s.output_dir;
    el("setCookie").value = s.cookies_browser || "";
    el("setCookieFile").value = s.cookies_file || "";
    el("setBridge").checked = s.browser_bridge !== false;
    el("setBrowserExe").value = s.browser_exe || "";
    el("setConcurrency").value = s.concurrency;
    el("setKeep").checked = !!s.keep_source;
    el("verLine").innerHTML = `ffmpeg：${s.ffmpeg}<br>yt-dlp：${s.ytdlp}<br>服务：127.0.0.1（仅本机访问）`;
    el("footInfo").textContent = `SoundFerry v1.0 · 输出至 ${s.output_dir}`;
  } catch (e) { if (!silent) toast(e.message, "err"); }
}

async function openSettings() {
  el("settingsMask").classList.remove("hidden");
  loadSettings();
}

async function saveSettings() {
  try {
    await API.post("/api/settings", {
      output_dir: el("setOutput").value.trim(),
      cookies_browser: el("setCookie").value,
      cookies_file: el("setCookieFile").value.trim(),
      browser_bridge: el("setBridge").checked,
      browser_exe: el("setBrowserExe").value.trim(),
      concurrency: Number(el("setConcurrency").value) || 2,
      keep_source: el("setKeep").checked,
    });
    toast("设置已保存", "ok");
    el("settingsMask").classList.add("hidden");
    loadSettings(true);
  } catch (e) { toast(e.message, "err"); }
}

async function updateYtdlp() {
  const btn = el("btnUpdateYtdlp");
  btn.disabled = true; btn.textContent = "检查中…";
  try {
    const r = await API.post("/api/update-ytdlp", {});
    toast(r.message, r.ok ? "ok" : "err");
    loadSettings(true);
  } catch (e) { toast(e.message, "err"); }
  finally { btn.disabled = false; btn.textContent = "检查更新解析器"; }
}

async function pickCookieFile() {
  try {
    const r = await API.post("/api/pick-cookie-file", {});
    if (r.ok && r.path) {
      el("setCookieFile").value = r.path;
      toast("已选择 cookies.txt，记得点保存", "ok");
    }
  } catch (e) { toast(e.message, "err"); }
}

async function openOutput() {
  try { await API.post("/api/open", { path: el("setOutput").value.trim() || null }); }
  catch (e) { toast(e.message, "err"); }
}

function escapeHtml(s) {
  return (s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

init();
