"use strict";

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => Array.from(el.querySelectorAll(sel));
const state = { moments: [], total: 0, sources: [], stats: null };
let searchTimer = null;
let momentsSeq = 0;

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

async function api(path, opts = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), opts.timeout || 30000);
  const { timeout, ...rest } = opts;
  try {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(rest.headers || {}) },
      ...rest,
      signal: rest.signal || controller.signal,
    });
    if (!res.ok) {
      let msg = res.statusText;
      try { msg = (await res.json()).error || msg; } catch (_) {}
      throw new Error(msg);
    }
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 3200);
}

function imageSrc(m) {
  if (m.image_path) return "/" + m.image_path.replace(/^\/+/, "");
  return m.image_url || "";
}

function yearLabel(m) {
  if (m.year) return String(m.year);
  if (m.date_text) return m.date_text.slice(0, 4);
  return "年代未知";
}

function verificationLabel(v) {
  return ({ archive: "档案/百科", social: "社媒线索", disputed: "有争议", unverified: "未核实" })[v] || "未核实";
}

function sourceLabel(m) {
  return m.source_name || m.source_id || "未知来源";
}

function dateLabel(m) {
  return m.date_text || (m.year ? String(m.year) : "日期未知");
}

function card(m) {
  const src = imageSrc(m);
  const tags = (m.tags || []).slice(0, 3).map(t => `<span class="tag">${esc(t)}</span>`).join("");
  return `
  <article class="card" data-id="${esc(m.id)}">
    <div class="thumb ${src ? "" : "noimg"}">
      ${src ? `<img loading="lazy" src="${esc(src)}" alt="${esc(m.title)}">` : `<div class="noimg-label">无图片</div>`}
      <span class="year-badge">${esc(yearLabel(m))}</span>
      ${m.media_type === "video" ? `<span class="video-badge">视频封面</span>` : ""}
    </div>
    <div class="card-body">
      <div class="card-kicker">
        <span class="badge ${esc(m.verification || "unverified")}">${esc(verificationLabel(m.verification))}</span>
        <span class="source-name">${esc(sourceLabel(m))}</span>
      </div>
      <h3>${esc(m.title)}</h3>
      <div class="tags">${tags}</div>
    </div>
  </article>`;
}

function bindImageFallbacks() {
  $$("#grid img").forEach(img => {
    img.addEventListener("error", () => {
      const box = img.closest(".thumb");
      if (!box) return;
      box.classList.add("noimg");
      img.remove();
      if (!box.querySelector(".noimg-label")) {
        const d = document.createElement("div");
        d.className = "noimg-label";
        d.textContent = "图片加载失败";
        box.appendChild(d);
      }
    }, { once: true });
  });
}

function renderGrid() {
  $("#grid").innerHTML = state.moments.map(card).join("");
  $("#empty").classList.toggle("hidden", state.moments.length > 0);
  $("#metaLine").textContent = `${state.moments.length} / ${state.total} 条 · ${$("#sort").selectedOptions[0].text}`;
  bindImageFallbacks();
}

async function loadStats() {
  try {
    state.stats = await api("/api/stats");
    const s = state.stats;
    const years = s.year_min && s.year_max ? `${s.year_min}–${s.year_max}` : "—";
    $("#stats").innerHTML = `
      <span><b>${s.moments || 0}</b> 个瞬间</span>
      <span><b>${s.with_image || 0}</b> 有图</span>
      <span><b>${s.sources || 0}</b> 信源</span>
      <span><b>${years}</b> 年代跨度</span>
      <span><b>${(s.by_decade || []).length}</b> 个十年段</span>`;
  } catch (_) { /* keep page usable */ }
}

async function loadSources() {
  try {
    const d = await api("/api/sources");
    state.sources = d.items || [];
    const sel = $("#source");
    const current = sel.value;
    sel.innerHTML = '<option value="">全部信源</option>' + state.sources.map(s =>
      `<option value="${esc(s.id)}">${esc(s.name)} (${s.moment_count || 0})</option>`).join("");
    sel.value = current;
  } catch (_) {}
}

async function loadMoments() {
  const seq = ++momentsSeq;
  const q = $("#q").value.trim();
  const params = new URLSearchParams({ limit: "120", sort: $("#sort").value });
  if (q) params.set("q", q);
  if ($("#yearFrom").value) params.set("year_from", $("#yearFrom").value);
  if ($("#yearTo").value) params.set("year_to", $("#yearTo").value);
  if ($("#source").value) params.set("source", $("#source").value);
  if ($("#hasImage").checked) params.set("has_image", "1");
  try {
    const d = await api("/api/moments?" + params.toString());
    if (seq !== momentsSeq) return;
    state.moments = d.items || [];
    state.total = d.total || 0;
    renderGrid();
  } catch (err) {
    if (seq === momentsSeq) toast("加载失败：" + err.message);
  }
}

async function openDetail(id) {
  try {
    const m = await api("/api/moments/" + encodeURIComponent(id));
    const src = imageSrc(m);
    const tags = (m.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join("");
    const people = (m.people || []).map(p => `<span class="tag person">${esc(p)}</span>`).join("");
    $("#detailBody").innerHTML = `
      <div class="detail-kicker">
        <span class="badge ${esc(m.verification || "unverified")}">${esc(verificationLabel(m.verification))}</span>
        <span class="hint">${esc(sourceLabel(m))}</span>
      </div>
      <h2>${esc(m.title)}</h2>
      <div class="detail-date">${esc(dateLabel(m))}${m.location ? " · " + esc(m.location) : ""}</div>
      ${src ? `<div class="detail-image"><img src="${esc(src)}" alt="${esc(m.title)}"></div>` : ""}
      <div class="detail-desc">${esc(m.description || "（无描述）")}</div>
      ${tags || people ? `<div class="tags">${people}${tags}</div>` : ""}
      <dl class="meta-list">
        <dt>信源</dt><dd>${esc(sourceLabel(m))}</dd>
        <dt>图片版权</dt><dd>${esc(m.image_license || "未知")}</dd>
        <dt>图片署名</dt><dd>${esc(m.image_credit || "未知")}</dd>
        <dt>核实提示</dt><dd>${esc(m.verification_note || "无")}</dd>
      </dl>
      <div class="detail-actions">
        ${m.source_url ? `<a class="btn" href="${esc(m.source_url)}" target="_blank" rel="noopener">打开原文 / 文件页</a>` : ""}
        <button class="btn" id="copyCaption">复制说明</button>
      </div>`;
    $("#detail").classList.add("open");
    $("#copyCaption")?.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(`${m.title}\n\n${m.description || ""}\n\n来源：${sourceLabel(m)}\n${m.source_url || ""}`);
        toast("已复制");
      } catch (_) { toast("复制失败"); }
    });
    const img = $("#detailBody img");
    img?.addEventListener("error", () => { img.style.display = "none"; });
  } catch (err) {
    toast("打开失败：" + err.message);
  }
}

function closeDetail() {
  $("#detail").classList.remove("open");
}

function resetFilters() {
  $("#q").value = "";
  $("#yearFrom").value = "";
  $("#yearTo").value = "";
  $("#source").value = "";
  $("#sort").value = "recent";
  $("#hasImage").checked = true;
  loadMoments();
}

async function randomMoment() {
  try {
    const m = await api("/api/random");
    await openDetail(m.id);
  } catch (err) { toast("还没有可用的图片"); }
}

async function syncNow() {
  const btn = $("#syncBtn");
  btn.disabled = true;
  btn.textContent = "同步中…";
  try {
    await api("/api/refresh", { method: "POST", body: JSON.stringify({ force: true }) });
    toast("已开始同步，完成后会自动刷新");
    const started = Date.now();
    const timer = setInterval(async () => {
      try {
        const h = await api("/api/health");
        if (!h.sync?.running || Date.now() - started > 180000) {
          clearInterval(timer);
          await Promise.all([loadStats(), loadSources(), loadMoments()]);
          btn.disabled = false;
          btn.textContent = "同步";
          toast(h.sync?.last_error ? "同步完成，部分源失败" : "同步完成");
        }
      } catch (_) {
        if (Date.now() - started > 180000) {
          clearInterval(timer);
          btn.disabled = false;
          btn.textContent = "同步";
        }
      }
    }, 2500);
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "同步";
    toast("同步失败：" + err.message);
  }
}

function bind() {
  $("#q").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadMoments, 300);
  });
  $("#q").addEventListener("keydown", e => {
    if (e.key === "Enter") { e.preventDefault(); clearTimeout(searchTimer); loadMoments(); }
    if (e.key === "Escape") { e.preventDefault(); $("#q").value = ""; loadMoments(); }
  });
  for (const id of ["#yearFrom", "#yearTo", "#source", "#sort", "#hasImage"]) {
    $(id).addEventListener("change", loadMoments);
  }
  $("#resetBtn").addEventListener("click", resetFilters);
  $("#clearAll").addEventListener("click", resetFilters);
  $("#randomBtn").addEventListener("click", randomMoment);
  $("#syncBtn").addEventListener("click", syncNow);
  $("#closeDetail").addEventListener("click", closeDetail);
  $("#grid").addEventListener("click", e => {
    const card = e.target.closest("[data-id]");
    if (card) openDetail(card.dataset.id);
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") closeDetail();
  });
}

async function boot() {
  bind();
  await Promise.all([loadStats(), loadSources()]);
  await loadMoments();
}

boot().catch(err => toast("初始化失败：" + err.message));
