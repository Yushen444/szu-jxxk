const state = {
  courses: [],
  courseId: null,
  courseLectures: null,
  lectureId: null,
  lectureData: null,
  hls: null,
  stream: localStorage.getItem("jxxk.stream") || "PC",
  hideStudent: localStorage.getItem("jxxk.hideStudent") !== "0",
  autoScroll: true,
  lastActiveSeg: -1,
  manualScrollUntil: 0,
  searchQuery: "",
  searchRows: null,
  transcriptFilter: "",
  pendingSeek: null,
  progressTimer: null,
};

const $ = (id) => document.getElementById(id);

function toast(msg, ms = 2000) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), ms);
}

async function api(path, opts = {}) {
  const r = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!r.ok) {
    let detail = r.statusText;
    try { detail = (await r.json()).detail || detail; } catch {}
    throw new Error(detail);
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}

function fmtTime(sec) {
  sec = Math.floor(sec || 0);
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return h > 0
    ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
    : `${m}:${String(s).padStart(2, "0")}`;
}

function fmtBytes(n) {
  if (!n) return "0 MB";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return n.toFixed(i >= 2 ? 1 : 0) + " " + units[i];
}

function fmtDate(s) {
  if (!s) return "";
  return s.slice(0, 16).replace("T", " ");
}

function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

function escRe(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function highlight(text, terms) {
  let out = esc(text);
  for (const t of terms) {
    if (!t) continue;
    out = out.replace(new RegExp(escRe(esc(t)), "g"), (m) => `<mark>${m}</mark>`);
  }
  return out;
}

function debounce(fn, ms) {
  let t;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
}

// ---------- 路由 ----------

function navigate(hash) {
  if (location.hash === hash) handleRoute();
  else location.hash = hash;
}

async function handleRoute() {
  const h = location.hash || "#/";
  const mCourse = h.match(/^#\/course\/(.+)$/);
  const mLec = h.match(/^#\/lecture\/(.+)$/);
  try {
    if (mLec) {
      await openLecture(decodeURIComponent(mLec[1]), false);
    } else if (mCourse) {
      await openCourse(decodeURIComponent(mCourse[1]), false);
    } else {
      state.courseId = null;
      state.lectureId = null;
      state.courseLectures = null;
      destroyPlayer();
      renderSidebar();
      renderEmpty();
    }
  } catch (e) {
    toast("加载失败: " + e.message);
  }
}

// ---------- 侧边栏 ----------

const searchInput = $("searchInput");
const searchClear = $("searchClear");

searchInput.addEventListener("input", debounce(() => {
  state.searchQuery = searchInput.value.trim();
  searchClear.style.display = state.searchQuery ? "block" : "none";
  if (state.searchQuery) runSearch(state.searchQuery);
  else { state.searchRows = null; renderSidebar(); }
}, 260));

searchInput.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    searchInput.value = "";
    searchInput.dispatchEvent(new Event("input"));
    searchInput.blur();
  }
});

searchClear.onclick = () => {
  searchInput.value = "";
  searchInput.dispatchEvent(new Event("input"));
  searchInput.focus();
};

$("btnGaps").onclick = openGapsModal;
$("tokenPill").onclick = refreshToken;
$("cachePill").onclick = openCacheModal;
$("btnSync").onclick = syncCourses;

async function runSearch(q) {
  const el = $("sideContent");
  el.innerHTML = `<div class="loading"><span class="spin"></span>检索中</div>`;
  try {
    const rows = await api(`/api/search?q=${encodeURIComponent(q)}`);
    if (state.searchQuery !== q) return;
    state.searchRows = rows;
    renderSidebar();
  } catch (e) {
    el.innerHTML = `<div class="side-empty" style="color:var(--err)">${esc(e.message)}</div>`;
  }
}

function renderSidebar() {
  const el = $("sideContent");
  if (state.searchQuery) { renderSearchResults(el); return; }
  if (state.courseId) { renderCourseSidebar(el); return; }
  renderCourseList(el);
}

function renderCourseList(el) {
  if (!state.courses.length) {
    el.innerHTML = `<div class="side-empty">还没有课程<br><button style="margin-top:8px" onclick="syncCourses()">同步课程</button></div>`;
    return;
  }
  const groups = {};
  for (const c of state.courses) (groups[c.semester || "未知学期"] ||= []).push(c);
  let html = `<div class="side-list">`;
  for (const sem of Object.keys(groups)) {
    html += `<div class="semester">${esc(sem)}</div>`;
    for (const c of groups[sem]) {
      const total = c.lecture_count || 0;
      const ok = c.transcript_ok || 0;
      const cls = total && ok === total ? "ok" : ok ? "warn" : "err";
      html += `<div class="course-item" data-id="${esc(c.id)}">
        <div class="name">${esc(c.name)}</div>
        <div class="meta">
          <span>${esc(c.teacher || "")}</span>
          <span class="spacer"></span>
          <span class="badge ${cls}">文字稿 ${ok}/${total}</span>
        </div>
      </div>`;
    }
  }
  html += `</div>`;
  el.innerHTML = html;
  el.querySelectorAll(".course-item").forEach((node) => {
    node.onclick = () => navigate(`#/course/${encodeURIComponent(node.dataset.id)}`);
  });
}

function renderCourseSidebar(el) {
  const course = state.courses.find((c) => c.id === state.courseId);
  const lectures = state.courseLectures || [];
  let html = `<div class="course-head">
    <button class="ghost back" onclick="navigate('#/')">← 全部课程</button>
    <div class="name">${esc(course ? course.name : "")}</div>
    <div class="meta">${esc(course ? (course.teacher || "") + " · " + (course.semester || "") : "")}</div>
    <div class="actions">
      <button onclick="syncLectures()">同步课次</button>
      <a class="btn" href="/api/courses/${encodeURIComponent(state.courseId)}/export">导出整门课</a>
    </div>
  </div>`;
  html += `<div class="side-list">`;
  if (!lectures.length) {
    html += `<div class="side-empty">这门课还没有课次，点「同步课次」获取</div>`;
  } else {
    for (const l of lectures) {
      const badge = l.transcript_state === "ok"
        ? '<span class="badge ok">文字稿</span>'
        : l.transcript_state === "thin"
          ? '<span class="badge warn">残缺</span>'
          : '<span class="badge err">无文字稿</span>';
      const seen = l.position > 5 ? `<span class="seen">看到 ${fmtTime(l.position)}</span>` : "";
      html += `<div class="lecture-item ${l.media_id === state.lectureId ? "active" : ""}" data-id="${esc(l.media_id)}">
        <div class="title">${esc(l.title)}</div>
        <div class="meta"><span>${esc(fmtDate(l.start_time))}</span>${badge}${seen}</div>
      </div>`;
    }
  }
  html += `</div>`;
  el.innerHTML = html;
  el.querySelectorAll(".lecture-item").forEach((node) => {
    node.onclick = () => navigate(`#/lecture/${encodeURIComponent(node.dataset.id)}`);
  });
}

function renderSearchResults(el) {
  const rows = state.searchRows || [];
  const terms = state.searchQuery.split(/\s+/).filter(Boolean);
  if (!rows.length) {
    el.innerHTML = `<div class="side-empty">没有匹配「${esc(state.searchQuery)}」的文字稿</div>`;
    return;
  }
  el.innerHTML = `<div class="side-list">
    <div class="semester">找到 ${rows.length} 条</div>
    ${rows.map((r) => {
      const snippet = r.text.length > 140 ? r.text.slice(0, 140) + "…" : r.text;
      return `<div class="search-result" data-media="${esc(r.media_id)}" data-sec="${r.begin_sec}">
        <div class="src"><span>${esc(r.course_name)}</span><span>·</span><span class="ts">${fmtTime(r.begin_sec)}</span></div>
        <div class="snip">${highlight(snippet, terms)}</div>
      </div>`;
    }).join("")}
  </div>`;
  el.querySelectorAll(".search-result").forEach((node) => {
    node.onclick = () => {
      state.pendingSeek = Number(node.dataset.sec);
      navigate(`#/lecture/${encodeURIComponent(node.dataset.media)}`);
    };
  });
}

// ---------- 空状态 ----------

function renderEmpty() {
  $("content").innerHTML = `<div class="empty-state">
    <div class="big">选择左侧的课程开始复习</div>
    <div class="hint">点击课程查看课次，再点课次播放录像。<br>
    播放时文字稿会跟随进度高亮，点击任意一句可跳转。<br>
    顶部搜索框可检索全部课程的文字稿。</div>
    <div class="hint"><kbd>空格</kbd> 播放/暂停 · <kbd>←</kbd> <kbd>→</kbd> 快退/快进 5 秒</div>
  </div>`;
}

// ---------- 课程与课次加载 ----------

async function loadCourses() {
  state.courses = await api("/api/courses");
  updateHeaderStats();
  renderSidebar();
}

async function openCourse(courseId, updateHash = true) {
  if (updateHash) { navigate(`#/course/${encodeURIComponent(courseId)}`); return; }
  destroyPlayer();
  state.courseId = courseId;
  state.lectureId = null;
  state.lectureData = null;
  state.courseLectures = await api(`/api/courses/${encodeURIComponent(courseId)}/lectures`);
  renderSidebar();
  renderCourseOverview();
}

function renderCourseOverview() {
  const course = state.courses.find((c) => c.id === state.courseId);
  const lectures = state.courseLectures || [];
  const ok = lectures.filter((l) => l.transcript_state === "ok").length;
  $("content").innerHTML = `<div class="empty-state">
    <div class="big">${esc(course ? course.name : "")}</div>
    <div class="hint">${lectures.length} 节课，其中 ${ok} 节有可用文字稿<br>从左侧选择课次开始播放</div>
  </div>`;
}

async function openLecture(mediaId, updateHash = true) {
  if (updateHash) { navigate(`#/lecture/${encodeURIComponent(mediaId)}`); return; }
  const data = await api(`/api/lectures/${encodeURIComponent(mediaId)}`);
  if (state.lectureId !== mediaId) destroyPlayer();
  state.lectureId = mediaId;
  state.lectureData = data;
  state.lastActiveSeg = -1;
  state.transcriptFilter = "";
  if (state.courseId !== data.course_id) {
    state.courseId = data.course_id;
    state.courseLectures = await api(`/api/courses/${encodeURIComponent(data.course_id)}/lectures`);
  }
  renderSidebar();
  renderPlayer(data);
}

async function syncCourses() {
  const btn = $("btnSync");
  btn.disabled = true;
  btn.innerHTML = '<span class="spin"></span> 同步中';
  try {
    const r = await api("/api/sync/courses", { method: "POST" });
    await loadCourses();
    toast(`已同步 ${r.synced} 门课程`);
  } catch (e) {
    toast("同步失败: " + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "同步课程";
  }
}

async function syncLectures() {
  try {
    const r = await api(`/api/sync/lectures/${encodeURIComponent(state.courseId)}`, { method: "POST" });
    state.courseLectures = await api(`/api/courses/${encodeURIComponent(state.courseId)}/lectures`);
    renderSidebar();
    toast(`已同步 ${r.synced} 节课`);
  } catch (e) {
    toast("同步失败: " + e.message);
  }
}

// ---------- 播放页 ----------

function destroyPlayer() {
  if (state.hls) { state.hls.destroy(); state.hls = null; }
  if (state.progressTimer) { clearInterval(state.progressTimer); state.progressTimer = null; }
  const v = $("video");
  if (v) { v.pause(); v.removeAttribute("src"); v.load(); }
  window.removeEventListener("beforeunload", saveProgress);
}

function renderPlayer(data) {
  const content = $("content");
  content.innerHTML = `
    <div class="player-view">
      <div class="lecture-head">
        <div class="info">
          <div class="title">${esc(data.title)}</div>
          <div class="meta">${esc(data.course_name || "")} · ${esc(fmtDate(data.start_time))}${data.duration ? " · " + fmtTime(data.duration) : ""}</div>
        </div>
        <div class="actions">
          <a class="btn" href="/api/lectures/${encodeURIComponent(data.media_id)}/export" title="导出带时间戳的文字稿">导出 Markdown</a>
          <button onclick="extractAudio()" id="btnAudio" title="提取音频（约 31 MB）">导出音频</button>
        </div>
      </div>
      <div class="player-pane" id="playerPane">
        <div class="player-wrap">
          <video id="video" controls playsinline></video>
          <div class="player-error" id="playerError" style="display:none"></div>
        </div>
        <div class="player-bar">
          <span class="time" id="timeLabel">0:00 / 0:00</span>
          <span class="spacer"></span>
          <span id="streamBtns" class="segmented"></span>
          <label class="toggle"><input type="checkbox" id="hideStudent" ${state.hideStudent ? "checked" : ""}> 隐藏学生发言</label>
        </div>
      </div>
      <div class="splitter h" id="videoSplitter" title="拖动调整视频与文字稿高度（双击恢复默认）"></div>
      <div class="transcript-pane">
        <div class="transcript-head">
          <span class="count" id="segCount"></span>
          <span class="spacer"></span>
          <input id="transcriptFilter" type="search" placeholder="在本节文字稿内筛选" value="">
          <button onclick="syncTranscript()" id="btnTranscript">同步文字稿</button>
        </div>
        <div class="transcript" id="transcript"></div>
      </div>
    </div>
  `;
  applyVideoHeight();
  bindVideoSplitter();
  renderTranscript(data.segments || []);
  renderStreamButtons();
  initPlayer(data);
}

function renderStreamButtons() {
  const labels = { PC: "电脑画面", TP: "教师画面", PRIMARY: "主画面" };
  const el = $("streamBtns");
  el.innerHTML = Object.entries(labels).map(([k, v]) =>
    `<button class="${state.stream === k ? "active" : ""}" data-stream="${k}">${v}</button>`
  ).join("");
  el.querySelectorAll("button").forEach((b) => {
    b.onclick = () => switchStream(b.dataset.stream);
  });
}

function renderTranscript(segs) {
  const el = $("transcript");
  if (!el) return;
  if (!segs.length) {
    el.innerHTML = `<div class="empty-state" style="padding:48px">
      <div class="big" style="font-size:14px">这节课还没有文字稿</div>
      <div class="hint">平台语音识别未产出。可以尝试「同步文字稿」，或直接播放视频。</div>
      <button onclick="syncTranscript()">同步文字稿</button>
    </div>`;
    $("segCount").textContent = "0 段";
    return;
  }
  el.innerHTML = segs.map((s, i) => {
    const isStudent = s.speaker && s.speaker.includes("学生");
    return `<div class="seg ${isStudent ? "student" : ""}" data-i="${i}" data-sec="${s.begin_sec}" data-text="${esc(s.text)}">
      <span class="ts">${fmtTime(s.begin_sec)}</span>
      <span class="txt"><span class="who">${esc(s.speaker || "")}</span>${esc(s.text)}</span>
    </div>`;
  }).join("");
  el.querySelectorAll(".seg").forEach((node) => {
    node.onclick = () => seek(Number(node.dataset.sec));
  });
  el.addEventListener("wheel", () => { state.manualScrollUntil = Date.now() + 5000; }, { passive: true });
  el.addEventListener("touchmove", () => { state.manualScrollUntil = Date.now() + 5000; }, { passive: true });
  applyTranscriptFilter();
}

function applyTranscriptFilter() {
  const q = state.transcriptFilter.trim().toLowerCase();
  const segs = document.querySelectorAll(".seg");
  let shown = 0;
  segs.forEach((node) => {
    const isStudent = node.classList.contains("student");
    let show = !(state.hideStudent && isStudent);
    if (show && q) show = node.dataset.text.toLowerCase().includes(q);
    node.style.display = show ? "" : "none";
    if (show) shown++;
  });
  const total = segs.length;
  $("segCount").textContent = q ? `${shown} / ${total} 段` : `${total} 段`;
}

function showPlayerError(msg, withTokenButton = true) {
  const el = $("playerError");
  if (!el) return;
  el.innerHTML = `<div class="msg">${esc(msg)}</div>
    <div class="actions">
      <button class="primary" onclick="retryStream()">重试</button>
      ${withTokenButton ? '<button onclick="refreshToken()">刷新凭证</button>' : ""}
    </div>`;
  el.style.display = "flex";
}

function hidePlayerError() {
  const el = $("playerError");
  if (el) el.style.display = "none";
}

async function retryStream() {
  hidePlayerError();
  if (state.lectureId) await openLecture(state.lectureId, false);
}

async function refreshToken() {
  let s;
  try { s = await api("/api/token"); } catch { s = { tabbit: false }; }
  if (!s.tabbit) { openTokenModal(); return; }
  const pill = $("tokenPill");
  const prev = $("tokenText").textContent;
  $("tokenText").textContent = "刷新中…";
  pill.disabled = true;
  try {
    await api("/api/token", { method: "POST" });
    toast("凭证已刷新");
    await updateTokenStatus();
    if (state.lectureId && $("playerError")?.style.display !== "none") await retryStream();
  } catch (e) {
    toast("刷新凭证失败: " + e.message);
    if (state.lectureId) showPlayerError(e.message);
    $("tokenText").textContent = prev;
  } finally {
    pill.disabled = false;
  }
}

function openTokenModal() {
  openModal("平台凭证", `
    <div style="font-size:13px;line-height:1.8;color:var(--muted);margin-bottom:12px">
      本机没有检测到 Tabbit 自动刷新工具，需要手动填写凭证：<br>
      1. 浏览器登录 <a href="https://jxxk.szu.edu.cn/index.html#/" target="_blank">jxxk.szu.edu.cn</a><br>
      2. 按 F12 打开开发者工具，切到 Network 面板，刷新页面<br>
      3. 点任意一条发往 <code>/university-</code> 的请求，从 Request Headers 复制 <code>token</code> 的值<br>
      4. 粘贴到下面，点击保存（约 12 小时后过期）
    </div>
    <textarea id="manualToken" rows="4" style="width:100%;font:12px/1.5 ui-monospace,Consolas,monospace;background:var(--panel-2);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:8px;resize:vertical" placeholder="粘贴 token 字符串"></textarea>
    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:10px">
      <button onclick="closeModal()">取消</button>
      <button class="primary" onclick="saveManualToken()">保存</button>
    </div>
  `);
}

async function saveManualToken() {
  const el = $("manualToken");
  const token = el.value.trim();
  if (!token) { toast("请粘贴 token"); return; }
  try {
    await api("/api/token/manual", { method: "POST", body: JSON.stringify({ token }) });
    closeModal();
    toast("凭证已保存");
    await updateTokenStatus();
    if (state.lectureId) await retryStream();
  } catch (e) {
    toast("保存失败: " + e.message);
  }
}

async function updateTokenStatus() {
  try {
    const s = await api("/api/token");
    const pill = $("tokenPill");
    const text = $("tokenText");
    pill.classList.remove("warn", "err");
    if (!s.valid) {
      pill.classList.add("err");
      text.textContent = s.tabbit ? "凭证已过期，点击刷新" : "凭证已过期，点击填写";
    } else {
      const min = Math.floor(s.remaining / 60);
      text.textContent = `凭证剩余 ${min} 分钟`;
      if (min < 30) pill.classList.add("warn");
    }
  } catch {}
}

async function updateHeaderStats() {
  try {
    const s = await api("/api/cache");
    $("cacheText").textContent = `缓存 ${fmtBytes(s.video_bytes + s.audio_bytes)}`;
  } catch {}
  await updateTokenStatus();
}

async function initPlayer(data) {
  const video = $("video");
  hidePlayerError();
  let urls = {};
  try {
    urls = await api(`/api/lectures/${encodeURIComponent(data.media_id)}/streams`);
  } catch (e) {
    showPlayerError("获取播放地址失败：" + e.message);
    return;
  }
  if (!urls[state.stream]) state.stream = Object.keys(urls)[0] || "PC";
  loadStream();

  video.addEventListener("timeupdate", () => {
    if (video.duration) {
      $("timeLabel").textContent = `${fmtTime(video.currentTime)} / ${fmtTime(video.duration)}`;
    }
    highlightSegment(video.currentTime);
  });
  video.addEventListener("loadedmetadata", () => {
    if (state.pendingSeek != null) {
      const t = state.pendingSeek;
      state.pendingSeek = null;
      video.currentTime = t;
      video.play().catch(() => {});
      toast(`跳转到 ${fmtTime(t)}`);
    } else if (data.position > 5 && data.position < video.duration - 10) {
      video.currentTime = data.position;
      toast(`从 ${fmtTime(data.position)} 继续播放`);
    }
  });
  video.addEventListener("play", startProgressTimer);
  video.addEventListener("pause", saveProgress);
  window.addEventListener("beforeunload", saveProgress);

  $("hideStudent").onchange = (e) => {
    state.hideStudent = e.target.checked;
    localStorage.setItem("jxxk.hideStudent", e.target.checked ? "1" : "0");
    applyTranscriptFilter();
  };
  const filter = $("transcriptFilter");
  filter.addEventListener("input", debounce(() => {
    state.transcriptFilter = filter.value;
    applyTranscriptFilter();
  }, 150));
}

function startProgressTimer() {
  if (state.progressTimer) return;
  state.progressTimer = setInterval(saveProgress, 10000);
}

function saveProgress() {
  const video = $("video");
  if (!video || !state.lectureId || !video.currentTime) return;
  api("/api/progress", {
    method: "POST",
    body: JSON.stringify({ media_id: state.lectureId, position_sec: video.currentTime }),
  }).catch(() => {});
}

function loadStream() {
  const video = $("video");
  if (state.hls) { state.hls.destroy(); state.hls = null; }
  const src = `/api/playlist/${encodeURIComponent(state.lectureId)}?stream=${state.stream}`;
  if (window.Hls && Hls.isSupported()) {
    const hls = new Hls({ maxBufferLength: 60 });
    let recovered = false;
    hls.on(Hls.Events.ERROR, (_, data) => {
      if (!data.fatal) return;
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR && !recovered) {
        recovered = true;
        hls.recoverMediaError();
        return;
      }
      let reason = "视频流加载失败";
      if (data.details === Hls.ErrorDetails.MANIFEST_LOAD_ERROR) {
        reason = "播放清单加载失败，可能是凭证已过期或登录已失效";
      } else if (data.details === Hls.ErrorDetails.MANIFEST_PARSING_ERROR) {
        reason = "播放清单解析失败，服务端可能返回了错误信息";
      } else if (data.type === Hls.ErrorTypes.NETWORK_ERROR) {
        reason = "分片加载失败，可能是播放地址签名已过期，请重试";
      }
      hls.destroy();
      state.hls = null;
      showPlayerError(reason + "。");
    });
    state.hls = hls;
    hls.loadSource(src);
    hls.attachMedia(video);
  } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
    video.src = src;
    video.addEventListener("error", () => showPlayerError("浏览器原生 HLS 播放失败，请重试或切换画面。"), { once: true });
  } else {
    showPlayerError("浏览器不支持 HLS 播放。");
  }
}

function switchStream(kind) {
  if (kind === state.stream) return;
  state.stream = kind;
  localStorage.setItem("jxxk.stream", kind);
  const t = $("video").currentTime;
  const wasPlaying = !$("video").paused;
  loadStream();
  $("video").addEventListener("loadedmetadata", () => {
    $("video").currentTime = t;
    if (wasPlaying) $("video").play().catch(() => {});
  }, { once: true });
  renderStreamButtons();
}

function seek(sec) {
  const v = $("video");
  v.currentTime = sec;
  v.play().catch(() => {});
}

function highlightSegment(t) {
  const nodes = Array.from(document.querySelectorAll(".seg")).filter((n) => n.style.display !== "none");
  if (!nodes.length) return;
  let idx = -1;
  for (let i = 0; i < nodes.length; i++) {
    if (Number(nodes[i].dataset.sec) <= t) idx = i; else break;
  }
  if (idx === state.lastActiveSeg) return;
  nodes.forEach((n) => n.classList.remove("active"));
  if (idx >= 0) {
    const node = nodes[idx];
    node.classList.add("active");
    if (Date.now() > state.manualScrollUntil) {
      const el = $("transcript");
      const top = node.offsetTop - el.clientHeight / 2 + node.offsetHeight / 2;
      el.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
    }
  }
  state.lastActiveSeg = idx;
}

async function syncTranscript() {
  const btn = $("btnTranscript");
  btn.disabled = true;
  btn.innerHTML = '<span class="spin"></span> 同步中';
  try {
    const r = await api(`/api/sync/transcript/${encodeURIComponent(state.lectureId)}`, { method: "POST" });
    toast(`文字稿已同步: ${r.segments} 段`);
    await openLecture(state.lectureId, false);
  } catch (e) {
    toast("同步失败: " + e.message);
    btn.disabled = false;
    btn.textContent = "同步文字稿";
  }
}

async function extractAudio() {
  const btn = $("btnAudio");
  btn.disabled = true;
  btn.innerHTML = '<span class="spin"></span> 提取中';
  try {
    const r = await api(`/api/audio/${encodeURIComponent(state.lectureId)}`, { method: "POST" });
    toast(`音频已提取 ${fmtBytes(r.bytes)}，开始下载`);
    window.location.href = `/api/audio/${encodeURIComponent(state.lectureId)}`;
    updateHeaderStats();
  } catch (e) {
    toast("提取失败: " + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "导出音频";
  }
}

// ---------- 弹窗 ----------

function closeModal() {
  $("modalRoot").innerHTML = "";
  window.removeEventListener("keydown", modalEsc);
}

function modalEsc(e) {
  if (e.key === "Escape") closeModal();
}

function openModal(title, bodyHtml) {
  $("modalRoot").innerHTML = `<div class="modal-mask" id="modalMask">
    <div class="modal">
      <div class="modal-head">${esc(title)}<span class="spacer"></span><button class="ghost" onclick="closeModal()">✕</button></div>
      <div class="modal-body">${bodyHtml}</div>
    </div>
  </div>`;
  $("modalMask").onclick = (e) => { if (e.target.id === "modalMask") closeModal(); };
  window.addEventListener("keydown", modalEsc);
}

async function openCacheModal() {
  openModal("缓存", `<div class="loading"><span class="spin"></span>读取中</div>`);
  try {
    const s = await api("/api/cache");
    $("modalRoot").querySelector(".modal-body").innerHTML = `
      <div class="cache-row">
        <div class="label">视频分片<div class="sub">${s.video_files} 个分片，播放时自动缓存，上限 20 GB</div></div>
        <strong>${fmtBytes(s.video_bytes)}</strong>
        <button onclick="clearCache('video')">清空</button>
      </div>
      <div class="cache-row">
        <div class="label">音频<div class="sub">${s.audio_files} 个文件，32 kbps 单声道</div></div>
        <strong>${fmtBytes(s.audio_bytes)}</strong>
        <button onclick="clearCache('audio')">清空</button>
      </div>`;
  } catch (e) {
    $("modalRoot").querySelector(".modal-body").innerHTML = `<div style="color:var(--err)">${esc(e.message)}</div>`;
  }
}

async function clearCache(kind) {
  try {
    const r = await api(`/api/cache/${kind}`, { method: "DELETE" });
    toast(`已释放 ${fmtBytes(r.freed)}`);
    await openCacheModal();
    await updateHeaderStats();
  } catch (e) {
    toast("清空失败: " + e.message);
  }
}

async function openGapsModal() {
  openModal("文字稿缺口", `<div class="loading"><span class="spin"></span>读取中</div>`);
  try {
    const rows = await api("/api/gaps");
    const body = $("modalRoot").querySelector(".modal-body");
    if (!rows.length) {
      body.innerHTML = `<div style="color:var(--ok)">全部课次都有文字稿</div>`;
      return;
    }
    const byCourse = {};
    for (const r of rows) (byCourse[r.course_name] ||= []).push(r);
    body.innerHTML = Object.entries(byCourse).map(([name, items]) =>
      `<div class="gap-group">
        <h4>${esc(name)} · ${items.length} 节</h4>
        ${items.map((r) => `<div class="gap-item" data-media="${esc(r.media_id)}">
          <span>${esc(r.title)}</span><span class="spacer"></span>
          <span class="badge ${r.transcript_state === "thin" ? "warn" : "err"}">${r.transcript_state === "thin" ? "残缺" : "无文字稿"}</span>
        </div>`).join("")}
      </div>`
    ).join("");
    body.querySelectorAll(".gap-item").forEach((node) => {
      node.onclick = () => { closeModal(); navigate(`#/lecture/${encodeURIComponent(node.dataset.media)}`); };
    });
  } catch (e) {
    $("modalRoot").querySelector(".modal-body").innerHTML = `<div style="color:var(--err)">${esc(e.message)}</div>`;
  }
}

// ---------- 可调整面板尺寸 ----------

const SIDEBAR_MIN = 220;
const SIDEBAR_MAX = 560;
const VIDEO_MIN = 180;

function readNum(key) {
  const v = Number(localStorage.getItem(key));
  return Number.isFinite(v) && v > 0 ? v : 0;
}

function applySidebarWidth() {
  const w = readNum("jxxk.sidebarW");
  if (w) document.documentElement.style.setProperty("--sidebar-w", `${w}px`);
}

function applyVideoHeight() {
  const h = readNum("jxxk.videoH");
  const pane = $("playerPane");
  if (!pane) return;
  const view = pane.closest(".player-view");
  const maxH = view ? view.clientHeight - VIDEO_MIN - 110 : 420;
  const target = h ? Math.min(h, Math.max(VIDEO_MIN, maxH)) : Math.min(420, Math.max(VIDEO_MIN, maxH));
  pane.style.height = `${target}px`;
}

function bindSidebarSplitter() {
  const splitter = $("sidebarSplitter");
  const sidebar = document.querySelector(".sidebar");
  if (!splitter || !sidebar) return;
  splitter.addEventListener("dblclick", () => {
    localStorage.removeItem("jxxk.sidebarW");
    document.documentElement.style.removeProperty("--sidebar-w");
  });
  splitter.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    splitter.setPointerCapture(e.pointerId);
    splitter.classList.add("dragging");
    const startX = e.clientX;
    const startW = sidebar.getBoundingClientRect().width;
    const move = (ev) => {
      const w = Math.min(SIDEBAR_MAX, Math.max(SIDEBAR_MIN, startW + ev.clientX - startX));
      document.documentElement.style.setProperty("--sidebar-w", `${w}px`);
      localStorage.setItem("jxxk.sidebarW", String(Math.round(w)));
    };
    const up = () => {
      splitter.classList.remove("dragging");
      splitter.removeEventListener("pointermove", move);
      splitter.removeEventListener("pointerup", up);
      splitter.removeEventListener("pointercancel", up);
    };
    splitter.addEventListener("pointermove", move);
    splitter.addEventListener("pointerup", up);
    splitter.addEventListener("pointercancel", up);
  });
}

function bindVideoSplitter() {
  const splitter = $("videoSplitter");
  const pane = $("playerPane");
  if (!splitter || !pane) return;
  splitter.addEventListener("dblclick", () => {
    localStorage.removeItem("jxxk.videoH");
    pane.style.height = "";
    applyVideoHeight();
  });
  splitter.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    splitter.setPointerCapture(e.pointerId);
    splitter.classList.add("dragging");
    const view = pane.closest(".player-view");
    const startY = e.clientY;
    const startH = pane.getBoundingClientRect().height;
    const move = (ev) => {
      const maxH = view ? view.clientHeight - VIDEO_MIN - 110 : 600;
      const h = Math.min(maxH, Math.max(VIDEO_MIN, startH + ev.clientY - startY));
      pane.style.height = `${h}px`;
      localStorage.setItem("jxxk.videoH", String(Math.round(h)));
    };
    const up = () => {
      splitter.classList.remove("dragging");
      splitter.removeEventListener("pointermove", move);
      splitter.removeEventListener("pointerup", up);
      splitter.removeEventListener("pointercancel", up);
    };
    splitter.addEventListener("pointermove", move);
    splitter.addEventListener("pointerup", up);
    splitter.addEventListener("pointercancel", up);
  });
}

// ---------- 键盘快捷键 ----------

window.addEventListener("keydown", (e) => {
  const tag = (e.target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return;
  const v = $("video");
  if (!v) return;
  if (e.code === "Space") { e.preventDefault(); if (v.paused) v.play().catch(() => {}); else v.pause(); }
  else if (e.code === "ArrowLeft") { e.preventDefault(); v.currentTime = Math.max(0, v.currentTime - 5); }
  else if (e.code === "ArrowRight") { e.preventDefault(); v.currentTime = Math.min(v.duration || 0, v.currentTime + 5); }
});

// ---------- 启动 ----------

async function boot() {
  applySidebarWidth();
  bindSidebarSplitter();
  window.addEventListener("resize", () => { if ($("playerPane")) applyVideoHeight(); });
  try {
    await loadCourses();
  } catch (e) {
    toast("加载课程失败: " + e.message);
  }
  await updateHeaderStats();
  try {
    const gaps = await api("/api/gaps");
    $("gapCount").textContent = gaps.length ? `(${gaps.length})` : "";
  } catch {}
  window.addEventListener("hashchange", handleRoute);
  await handleRoute();
}

boot();
