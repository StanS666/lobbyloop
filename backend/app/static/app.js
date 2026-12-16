const WD = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
const MODE = { playing: "播放中", idle: "空闲", blackout: "黑屏", asleep: "息屏", error: "出错" };
const STATUS = {
  untested: "未测试",
  ok: "可用",
  fail: "失败",
  sent: "已发送",
  pending: "等待电视",
  running: "执行中",
};
const METHOD = {
  ping: "网络连通",
  adb: "网络 ADB",
  adb_sleep: "ADB 休眠",
  adb_wakeup: "ADB 唤醒",
  wol: "网络唤醒",
  blackout: "应用内黑屏",
  device_admin: "本机息屏",
  mitv: "小米打开应用",
  power_method: "优先方式",
};
const ACTION = {
  sleep: "测试休眠",
  wakeup: "测试唤醒",
  wol: "网络唤醒",
  blackout: "黑屏",
  resume: "恢复播放",
  cycle_off: "到点关闭",
  cycle_on: "到点开启",
  probe: "探测",
  mitv: "打开播放器",
};

let powerTimer = 0;

const state = {
  me: null,
  health: null,
  view: "dashboard",
  param: "",
  data: null,
  media: [],
  screens: [],
  error: "",
  flash: "",
  loading: false,
  timer: null,
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

function bytes(n) {
  if (n == null || Number.isNaN(Number(n))) return "—";
  const units = ["B", "KB", "MB", "GB"];
  let value = Number(n);
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  const shown = index === 0 ? String(Math.round(value)) : value.toFixed(1);
  return `${shown} ${units[index]}`;
}

function ago(iso) {
  if (!iso) return "从未连接";
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000;
  if (Number.isNaN(seconds)) return "从未连接";
  if (seconds < 90) return "刚刚";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} 分钟前`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} 小时前`;
  return `${Math.floor(seconds / 86400)} 天前`;
}

function clockText(iso) {
  if (!iso) return "";
  return iso.replace("T", " ").slice(0, 16);
}

function pill(status) {
  const label = STATUS[status] || status || "未测试";
  return `<span class="pill ${esc(status || "untested")}">${esc(label)}</span>`;
}

async function api(path, options = {}) {
  const headers = { "X-Requested-With": "signage" };
  let body;
  if (options.form) {
    body = options.form;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  const response = await fetch(path, {
    method: options.method || "GET",
    headers,
    body,
    credentials: "same-origin",
  });
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/api/login")) state.me = null;
    const detail = data && data.detail;
    throw new Error(typeof detail === "string" ? detail : "请求失败");
  }
  return data;
}

function uploadFile(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/media");
    xhr.withCredentials = true;
    xhr.setRequestHeader("X-Requested-With", "signage");
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText || "{}"); } catch { data = {}; }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(data.detail || "上传失败"));
    };
    xhr.onerror = () => reject(new Error("上传失败，请检查网络"));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

function parseHash() {
  const parts = (location.hash || "#/").replace(/^#/, "").split("/").filter(Boolean);
  if (parts.length === 0) return { name: "dashboard" };
  if (parts[0] === "media") return { name: "media" };
  if (parts[0] === "playlists" && parts[1]) return { name: "playlist", param: parts[1] };
  if (parts[0] === "playlists") return { name: "playlists" };
  if (parts[0] === "screens" && parts[1]) return { name: "screen", param: parts[1] };
  if (parts[0] === "screens") return { name: "screens" };
  return { name: "dashboard" };
}

function setPoll() {
  clearInterval(state.timer);
  state.timer = null;
  if (state.me && state.view === "dashboard") {
    state.timer = setInterval(async () => {
      if (state.view !== "dashboard" || !state.me) return;
      try {
        state.data = await api("/api/dashboard");
        state.error = "";
        render();
      } catch (error) {
        if (!state.me) render();
      }
    }, 20000);
  }
}

function flash(message) {
  state.flash = message;
  const node = document.querySelector("#flash");
  if (node) node.textContent = message;
  else render();
  setTimeout(() => {
    if (state.flash !== message) return;
    state.flash = "";
    const current = document.querySelector("#flash");
    if (current) current.textContent = "";
  }, 4200);
}

function showError(message) {
  state.error = message;
  const node = document.querySelector("#form-error");
  if (!node) {
    render();
    return;
  }
  node.hidden = false;
  node.textContent = message;
}

function render() {
  const root = document.querySelector("#app");
  if (!state.me) {
    root.innerHTML = loginHtml();
    return;
  }
  const links = [
    ["dashboard", "#/", "总览"],
    ["media", "#/media", "素材"],
    ["playlists", "#/playlists", "排期"],
    ["screens", "#/screens", "屏幕"],
  ];
  const nav = links.map(([id, href, label]) => {
    const current = state.view === id || (id === "playlists" && state.view === "playlist") || (id === "screens" && state.view === "screen");
    return `<a href="${href}" ${current ? 'aria-current="page"' : ""}>${label}</a>`;
  }).join("");
  const warning = state.me.password_warning
    ? `<p class="banner">${esc(state.me.password_warning)}</p>`
    : "";
  root.innerHTML = `
    <div class="layout">
      <aside class="sider">
        <div class="brand">
          <img class="seal" src="/assets/favicon.svg" alt="" />
          <div>
            <p class="brand-en">LobbyLoop</p>
            <h1>循环展播</h1>
          </div>
        </div>
        <nav class="nav">${nav}</nav>
        <button class="logout" type="button" data-action="logout">退出登录</button>
      </aside>
      <main class="main">
        ${warning}
        <p id="flash" class="flash">${esc(state.flash)}</p>
        <p id="form-error" class="error"${state.error ? "" : " hidden"}>${esc(state.error)}</p>
        ${state.loading && !state.data ? `<p class="quiet">正在读取…</p>` : viewHtml()}
      </main>
    </div>`;
}

function loginHtml() {
  const warning = state.health && state.health.password_warning
    ? `<p class="banner">${esc(state.health.password_warning)}</p>`
    : "";
  const time = state.health
    ? `${state.health.timezone} · ${clockText(state.health.time)}`
    : "";
  return `
    <div class="login-wrap">
      <form class="card login-card stack" data-form="login">
        <img class="seal" src="/assets/favicon.svg" alt="" />
        <p class="brand-en">LobbyLoop</p>
        <h2>循环展播</h2>
        <p class="quiet">管理屏幕、上传素材，设置播放时间。</p>
        ${warning}
        ${state.error ? `<p class="error">${esc(state.error)}</p>` : ""}
        <label class="field">管理密码
          <input name="password" type="password" autocomplete="current-password" required />
        </label>
        <button class="btn clay" type="submit">进入</button>
        <p class="quiet">${esc(time)}</p>
      </form>
    </div>`;
}

function viewHtml() {
  if (state.view === "dashboard") return dashboardHtml();
  if (state.view === "media") return mediaHtml();
  if (state.view === "playlists") return playlistListHtml();
  if (state.view === "playlist") return playlistHtml();
  if (state.view === "screens") return screenListHtml();
  if (state.view === "screen") return screenHtml();
  return dashboardHtml();
}

function powerLabel(row) {
  if (row.power_source === "override" && row.power_mode === "blackout") return "临时息屏";
  if (row.power_source === "override") return "临时播放";
  if (row.power_mode === "blackout") return "时间表 · 息屏";
  if (row.power_source === "schedule_no_blackout" && row.schedule_playing === false) return "到了关闭时间，但没开黑屏";
  return "时间表 · 播放";
}

function dashboardHtml() {
  const data = state.data;
  if (!data) return "";
  const cards = (data.screens || []).map((screen) => {
    const online = screen.last_seen ? (screen.online ? "在线" : "离线") : "从未连接";
    const dot = screen.online ? "on" : "off";
    const playing = screen.current_media_name ? esc(screen.current_media_name) : "电视还没报告在播内容";
    return `
      <a class="card screen-card" href="#/screens/${esc(screen.id)}">
        <p class="kicker">${esc(screen.id)}</p>
        <h3>${esc(screen.name)}</h3>
        <p><span class="dot ${dot}"></span> ${online} · ${esc(ago(screen.last_seen))}</p>
        <p>${esc(MODE[screen.playback_mode] || "没有心跳")} · ${playing}</p>
        <p>${esc(powerLabel(screen))}</p>
        <p class="quiet">${screen.next_event ? esc((screen.next_event.kind === "on" ? "下次开机 " : "下次关机 ") + clockText(screen.next_event.at)) : "还没有开关机时间"}</p>
      </a>`;
  }).join("");
  const logs = (data.recent_logs || []).map(logItem).join("") || `<li class="quiet">还没有电源记录。</li>`;
  return `
    <div class="page-head">
      <div>
        <h2>门店屏幕</h2>
        <p class="quiet">${esc(data.timezone)} · 服务器 ${esc(clockText(data.server_time))} · 素材 ${data.media_count} · 排期 ${data.playlist_count}</p>
      </div>
    </div>
    <div class="cards">${cards}</div>
    <section class="panel" style="margin-top:14px">
      <h3>最近的电源记录</h3>
      <ul class="logs">${logs}</ul>
      <p class="help">在电视上填写服务器的局域网地址、屏幕编号和访问令牌。</p>
    </section>`;
}

function logItem(row) {
  return `<li>
    <span class="${row.success ? "log-ok" : "log-bad"}">${esc(clockText(row.created_at))} · ${esc(row.screen_name || row.screen_id || "")} · ${esc(ACTION[row.action] || row.action)} · ${esc(row.method)}</span>
    <span>${esc(row.message)}</span>
  </li>`;
}

function mediaHtml() {
  const items = (state.data && state.data.media) || [];
  const cards = items.map((item) => `
    <article class="card media-card">
      ${item.kind === "image"
        ? `<img class="thumb" alt="" src="${esc(item.thumb)}" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'thumb-fallback',textContent:'图'}))" />`
        : `<div class="thumb-fallback">视频</div>`}
      <div class="meta">
        <strong>${esc(item.name)}</strong>
        <span class="quiet">${item.kind === "video" ? "视频" : "图片"} · ${esc(bytes(item.size_bytes))}${item.duration_ms ? " · " + formatDuration(item.duration_ms) : ""}</span>
        <button class="btn ghost" type="button" data-action="delete-media" data-id="${esc(item.id)}" data-name="${esc(item.name)}">删除</button>
      </div>
    </article>`).join("");
  return `
    <div class="page-head">
      <div>
        <h2>素材</h2>
        <p class="quiet">氛围墙纸、项目介绍、节日活动。图片建议 1920×1080；4K 照片会在电视上缩小后再显示。视频用 H.264，1080p 或 4K 都可以。</p>
      </div>
    </div>
    <div class="drop" id="drop">
      <p>把图片或视频拖到这里，或从手机相册选择。支持 JPG、PNG、WEBP、MP4、WEBM、MKV、MOV。</p>
      <label class="btn ghost">选择文件
        <input id="file" class="file-input" type="file" accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime,.mkv" multiple />
      </label>
      <p id="upload-status" class="quiet"></p>
    </div>
    ${items.length ? `<div class="media-grid">${cards}</div>` : `<section class="panel"><h3>还没有素材</h3><p>上传一张图片或一段视频，就可以开始排期。</p></section>`}`;
}

function formatDuration(ms) {
  const total = Math.round(ms / 1000);
  const minutes = Math.floor(total / 60);
  return `${minutes}:${String(total % 60).padStart(2, "0")}`;
}

function playlistListHtml() {
  const rows = (state.data && state.data.playlists) || [];
  const cards = rows.map((row) => `
    <a class="card screen-card" href="#/playlists/${esc(row.id)}">
      <h3>${esc(row.name)}</h3>
      <p>${row.enabled ? "启用" : "停用"} · ${row.item_count} 条 · 优先级 ${row.priority}${row.exclusive ? " · 独占" : ""}</p>
      <p class="quiet">${row.screen_ids.length ? "屏幕 " + esc(row.screen_ids.join("、")) : "还没有指定屏幕"}</p>
    </a>`).join("");
  return `
    <div class="page-head">
      <div>
        <h2>排期</h2>
        <p class="quiet">日常氛围和节日活动分开建。节日排期勾选独占后，只在它真的有内容可播时盖过日常。</p>
      </div>
    </div>
    <form class="panel stack" data-form="create-playlist" style="margin-bottom:14px">
      <label class="field">新排期名称
        <input name="name" required placeholder="例如：日常氛围、春节活动" />
      </label>
      <button class="btn" type="submit">建立排期</button>
    </form>
    ${rows.length ? `<div class="cards">${cards}</div>` : `<section class="panel"><h3>还没有排期</h3><p>先建一个「日常氛围」，把默认屏幕勾上。</p></section>`}`;
}

function weekdayChecks(selected) {
  const set = new Set(selected && selected.length ? selected : [0, 1, 2, 3, 4, 5, 6]);
  return WD.map((label, index) => `
    <label class="chip"><input type="checkbox" name="wd" value="${index}" ${set.has(index) ? "checked" : ""}/> ${label}</label>
  `).join("");
}

function playlistHtml() {
  const row = state.data;
  if (!row) return "";
  const screenChecks = (state.screens || []).map((screen) => `
    <label class="chip"><input type="checkbox" name="screen" value="${esc(screen.id)}" ${row.screen_ids.includes(screen.id) ? "checked" : ""}/> ${esc(screen.name)}</label>
  `).join("") || `<p class="quiet">还没有屏幕。</p>`;
  const mediaOptions = (state.media || []).map((item) => `<option value="${esc(item.id)}">${esc(item.name)}</option>`).join("");
  const items = (row.items || []).map((item, index) => `
    <form class="card item" data-form="item" data-id="${esc(item.id)}">
      ${item.kind === "video"
        ? `<div class="thumb-fallback">视频</div>`
        : `<img class="thumb" alt="" src="${esc(item.thumb)}" />`}
      <div class="stack">
        <strong>${esc(item.name)}</strong>
        <label class="field">停留秒数（图片默认 10 秒；视频留空则播完）
          <input name="duration_sec" type="number" min="1" max="3600" value="${item.duration_sec ?? ""}" />
        </label>
        <div class="btn-row">
          <label class="field">开始日期 <input name="start_date" type="date" value="${esc(item.start_date || "")}" /></label>
          <label class="field">结束日期 <input name="end_date" type="date" value="${esc(item.end_date || "")}" /></label>
        </div>
        <div class="btn-row">
          <label class="field">每天开始 <input name="window_start" type="time" value="${esc(item.window_start || "")}" /></label>
          <label class="field">每天结束 <input name="window_end" type="time" value="${esc(item.window_end || "")}" /></label>
        </div>
        <div class="checks">${weekdayChecks(item.weekdays)}</div>
        <div class="btn-row">
          <button class="btn" type="submit">保存这条</button>
          <button class="btn ghost" type="button" data-action="move" data-id="${esc(item.id)}" data-dir="-1" ${index === 0 ? "disabled" : ""}>上移</button>
          <button class="btn ghost" type="button" data-action="move" data-id="${esc(item.id)}" data-dir="1" ${index === row.items.length - 1 ? "disabled" : ""}>下移</button>
          <button class="btn ghost" type="button" data-action="delete-item" data-id="${esc(item.id)}">移除</button>
        </div>
      </div>
    </form>`).join("");
  return `
    <div class="page-head">
      <div>
        <h2>${esc(row.name)}</h2>
        <p class="quiet">改完要点保存。日期留空表示不限。时段留空表示全天。结束时刻不包含在内，22:00 结束会在 22:00 换下一条。</p>
      </div>
      <button class="btn danger" type="button" data-action="delete-playlist">删除排期</button>
    </div>
    <form id="playlist-form" class="panel stack" data-form="playlist" style="margin-bottom:14px">
      <label class="field">名称 <input name="name" value="${esc(row.name)}" required /></label>
      <div class="checks">
        <label class="chip"><input type="checkbox" name="enabled" ${row.enabled ? "checked" : ""}/> 启用</label>
        <label class="chip"><input type="checkbox" name="exclusive" ${row.exclusive ? "checked" : ""}/> 独占（节日活动）</label>
      </div>
      <label class="field">优先级，数字越大越靠前
        <input name="priority" type="number" min="-20" max="100" value="${row.priority}" />
      </label>
      <div class="btn-row">
        <label class="field">排期开始 <input name="start_date" type="date" value="${esc(row.start_date || "")}" /></label>
        <label class="field">排期结束 <input name="end_date" type="date" value="${esc(row.end_date || "")}" /></label>
      </div>
      <div>
        <p class="quiet">播放到这些屏幕</p>
        <div class="checks">${screenChecks}</div>
      </div>
      <button class="btn" type="submit">保存排期</button>
    </form>
    ${items || `<section class="panel"><h3>这条排期还是空的</h3><p>从下面选一条素材加进来。</p></section>`}
    <form class="panel stack" data-form="add-item" style="margin-top:14px">
      <h3>加入素材</h3>
      ${mediaOptions
        ? `<label class="field">素材 <select name="media_id">${mediaOptions}</select></label><button class="btn" type="submit">加入排期</button>`
        : `<p>素材库是空的。<a href="#/media">先去上传</a>。</p>`}
    </form>`;
}

function screenListHtml() {
  const rows = (state.data && state.data.screens) || [];
  const cards = rows.map((screen) => `
    <a class="card screen-card" href="#/screens/${esc(screen.id)}">
      <p class="kicker">${esc(screen.id)}</p>
      <h3>${esc(screen.name)}</h3>
      <p class="quiet">${screen.tv_ip ? esc(screen.tv_ip) : "还没填电视 IP"}</p>
    </a>`).join("");
  return `
    <div class="page-head">
      <div>
        <h2>屏幕</h2>
        <p class="quiet">每加一台电视，新建一个编号，在播放器里填相同的编号。</p>
      </div>
    </div>
    <form class="panel stack" data-form="create-screen" style="margin-bottom:14px">
      <label class="field">编号（小写，电视里要填同一个）
        <input name="id" required placeholder="lobby" pattern="[a-z][a-z0-9-]{0,31}" />
      </label>
      <label class="field">名称 <input name="name" required placeholder="例如：走廊屏" /></label>
      <button class="btn" type="submit">添加屏幕</button>
    </form>
    <div class="cards">${cards}</div>`;
}

function lastSuccessText(row) {
  if (!row) return "还没有一次成功的开关机记录。";
  const method = { adb: "网络 ADB", wol: "网络唤醒", mitv: "小米 6095", app: "播放器" }[row.method] || row.method;
  const action = ACTION[row.action] || row.action;
  return `上次成功：${method} · ${action} · ${clockText(row.created_at)}。${row.message || ""}`;
}

function originAdvice() {
  const origin = location.origin;
  const lan = /^(https?:\/\/)(10\.|192\.168\.|172\.(1[6-9]|2\d|3[0-1])\.)/.test(origin);
  if (lan) {
    return `电视里的服务器地址填 ${origin} 。播放器只走局域网。`;
  }
  return "请填写电视能访问的服务器局域网地址和端口（默认 8780）。电视和服务器在不同设备上时，不能填 localhost。";
}

function screenHtml() {
  const data = state.data;
  if (!data || !data.screen) return "";
  const screen = data.screen;
  const beat = data.heartbeat;
  const preview = data.preview || { power: {}, items: [] };
  const active = (preview.items || []).filter((item) => item.active);
  let nowPlaying;
  if (preview.power && preview.power.mode === "blackout") {
    nowPlaying = "现在应息屏，不播出内容。";
  } else if (!active.length) {
    nowPlaying = "现在没有到点的内容，电视会停在品牌画面。";
  } else {
    nowPlaying = "现在应播：" + active.map((item) => item.name).join("、");
  }
  const days = (data.schedules || []).map((day) => `
    <div class="day-row">
      <label class="chip"><input type="checkbox" name="enabled-${day.weekday}" ${day.enabled ? "checked" : ""}/> ${WD[day.weekday]}</label>
      <label class="field">开 <input type="time" name="on-${day.weekday}" value="${esc(day.on_time || "")}" /></label>
      <label class="field">关 <input type="time" name="off-${day.weekday}" value="${esc(day.off_time || "")}" /></label>
    </div>`).join("");
  const diags = Object.entries(data.diagnostics || {}).map(([method, row]) => `
    <article class="card">
      <strong>${esc(METHOD[method] || method)}</strong>
      <div style="margin-top:8px">${pill(row.status)}</div>
      <p>${esc(row.detail || "还没有测过")}</p>
    </article>`).join("");
  const logs = (data.logs || []).map(logItem).join("") || `<li class="quiet">还没有记录。</li>`;
  const beatText = beat
    ? `${beat.online ? "在线" : "离线"} · ${ago(beat.reported_at)} · ${MODE[beat.mode] || beat.mode || "—"} · ${beat.current_media_name || "未报告内容"} · 缓存 ${beat.cache_count ?? "—"} 个 / ${bytes(beat.cache_bytes)} · 剩余 ${bytes(beat.free_bytes)} · ${beat.device_admin ? "已授权设备管理员" : "未授权设备管理员"}`
    : "电视还没有连过来。";
  return `
    <div class="page-head">
      <div>
        <h2>${esc(screen.name)}</h2>
        <p class="quiet">编号 ${esc(screen.id)} · ${esc(clockText(data.server_time))} ${esc(data.timezone)}</p>
      </div>
      ${screen.id === "main" ? "" : `<button class="btn danger" type="button" data-action="delete-screen">删除屏幕</button>`}
    </div>
    <section class="panel" style="margin-bottom:14px">
      <h3>播放器怎么填</h3>
      <p>${esc(originAdvice())}</p>
      <p>屏幕编号填 <code>${esc(screen.id)}</code>。按遥控器菜单键，或连续按五次方向上键（每次间隔不超过 2 秒），打开电视上的设置。</p>
      ${state.me.tv_token_required ? `<p>服务器开了播放器令牌。电视设置里的「访问令牌」要和服务器上的 TV_API_TOKEN 一致。</p>` : ""}
      <p>${esc(nowPlaying)}</p>
      <p class="quiet">心跳：${esc(beatText)}</p>
    </section>
    <form id="screen-form" class="panel stack" data-form="screen" style="margin-bottom:14px">
      <h3>电视和开关方式</h3>
      <label class="field">名称 <input name="name" value="${esc(screen.name)}" required /></label>
      <div class="btn-row">
        <label class="field">电视 IP <input name="tv_ip" value="${esc(screen.tv_ip)}" placeholder="192.0.2.20" /></label>
        <label class="field">ADB 端口 <input name="adb_port" type="number" value="${esc(screen.adb_port)}" /></label>
      </div>
      <label class="field">MAC 地址（网络唤醒用） <input name="mac" value="${esc(screen.mac)}" placeholder="02:00:00:00:00:01" /></label>
      <p class="help">ADB 连不上时：用电脑 USB 连接电视，执行 <code>adb tcpip 5555</code>，并在电视上点允许。只打开系统里的「ADB 调试」通常不会监听 5555。深度待机后这个端口会消失。</p>
      <div class="checks">
        <label class="chip"><input type="checkbox" name="adb_sleep_enabled" ${screen.adb_sleep_enabled ? "checked" : ""}/> ADB 休眠</label>
        <label class="chip"><input type="checkbox" name="adb_wake_enabled" ${screen.adb_wake_enabled ? "checked" : ""}/> ADB 唤醒</label>
        <label class="chip"><input type="checkbox" name="wol_enabled" ${screen.wol_enabled ? "checked" : ""}/> 网络唤醒</label>
        <label class="chip"><input type="checkbox" name="blackout_enabled" ${screen.blackout_enabled ? "checked" : ""}/> 到点黑屏</label>
      </div>
      <label class="field">备注 <textarea name="notes">${esc(screen.notes)}</textarea></label>
      <button class="btn" type="submit">保存屏幕</button>
    </form>
    <form class="panel" data-form="schedule" style="margin-bottom:14px">
      <h3>每周开关机</h3>
      <p class="help">排期时区：${esc(data.timezone)}。没启用的那天全天播放。关机时先黑屏，再尝试 ADB 休眠。开机时先发网络唤醒包，再尝试 ADB 唤醒，然后用小米 6095 接口把「循环展播」拉到前台。不要把本应用设成系统桌面，也不要停用 com.mitv.tvhome。临时黑屏会在下一个开关机点取消。</p>
      <button class="btn ghost" type="button" data-action="fill-hours" style="margin:8px 0">填入示例：每天 09:00 开、18:00 关</button>
      ${days}
      <button class="btn" type="submit" style="margin-top:12px">保存开关机时间</button>
    </form>
    <section class="panel" style="margin-bottom:14px">
      <h3>现在试一次</h3>
      <p class="help">${esc(lastSuccessText(data.last_success))}</p>
      <p class="help">休眠和唤醒会真的发到电视。黑屏只作用于播放器，面板多半还亮着。网络唤醒只能确认包已发出。唤醒之后会再试一次小米接口，把播放器打开。</p>
      <div class="btn-row">
        <button class="btn" type="button" data-action="power" data-power="sleep">测试 ADB 休眠</button>
        <button class="btn" type="button" data-action="power" data-power="wakeup">测试 ADB 唤醒</button>
        <button class="btn ghost" type="button" data-action="power" data-power="wol">发送网络唤醒包</button>
        <button class="btn ghost" type="button" data-action="power" data-power="mitv">用小米接口打开播放器</button>
        <button class="btn ghost" type="button" data-action="power" data-power="blackout">应用内黑屏</button>
        <button class="btn ghost" type="button" data-action="power" data-power="resume">恢复播放</button>
        <button class="btn ghost" type="button" data-action="probe">重新探测</button>
      </div>
    </section>
    <section style="margin-bottom:14px">
      <h3>哪些方法可用</h3>
      <div class="diag">${diags}</div>
      <details>
        <summary>这些结果说明什么</summary>
        <ul class="check-list help">
          <li>网络连通只说明 IP 能 ping 通，或 5555 端口开着。</li>
          <li>网络 ADB 要显示可用，才能发休眠和唤醒键。连不上时，先用 USB 执行 adb tcpip 5555。深度待机后这一项经常失败。</li>
          <li>ADB 休眠 / 唤醒标成可用，表示电源状态确实变了。部分设备会忽略 KEYCODE_SLEEP / KEYCODE_WAKEUP。电源开关键只在已经读到相反状态时用一次。</li>
          <li>网络唤醒永远只能标成已发送。待机后网卡常常断电，包发出去也不会亮。要在息屏、最好插网线时实试。</li>
          <li>小米打开应用走电视的 6095 端口，只能在系统还活着时把「循环展播」拉到前台。深度待机时这个端口是关的。</li>
          <li>应用内黑屏会停掉画面，背光通常还亮，不省电，但夜里不会继续放价格。</li>
          <li>澎湃 OS 3 没有设备管理员，播放器里不会显示那个按钮。它也不能把深度待机的电视叫起来。</li>
          <li>没有 HDMI-CEC，也没有智能插座。软件叫不醒的待机，只能用遥控器。</li>
        </ul>
      </details>
    </section>
    <section class="panel">
      <h3>记录</h3>
      <ul class="logs">${logs}</ul>
    </section>`;
}

async function loadRoute() {
  const route = parseHash();
  const changed = state.view !== route.name || state.param !== (route.param || "");
  if (changed) state.data = null;
  state.view = route.name;
  state.param = route.param || "";
  if (!state.me) {
    state.loading = false;
    render();
    setPoll();
    return;
  }
  state.loading = true;
  render();
  try {
    if (state.view === "dashboard") state.data = await api("/api/dashboard");
    else if (state.view === "media") state.data = await api("/api/media");
    else if (state.view === "playlists") state.data = await api("/api/playlists");
    else if (state.view === "screens") state.data = await api("/api/screens");
    else if (state.view === "playlist") {
      const [playlist, media, screens] = await Promise.all([
        api(`/api/playlists/${state.param}`),
        api("/api/media"),
        api("/api/screens"),
      ]);
      state.data = playlist;
      state.media = media.media;
      state.screens = screens.screens;
    } else if (state.view === "screen") {
      state.data = await api(`/api/screens/${state.param}`);
    }
    state.error = "";
  } catch (error) {
    state.error = error.message;
    if (!state.me) state.data = null;
  } finally {
    state.loading = false;
    render();
    setPoll();
  }
}

function formDays(form) {
  const days = [];
  for (let weekday = 0; weekday < 7; weekday += 1) {
    days.push({
      weekday,
      enabled: form.querySelector(`[name=enabled-${weekday}]`).checked,
      on_time: form.querySelector(`[name=on-${weekday}]`).value,
      off_time: form.querySelector(`[name=off-${weekday}]`).value,
    });
  }
  return days;
}

function itemBody(form) {
  const data = new FormData(form);
  const duration = String(data.get("duration_sec") || "").trim();
  const days = [...form.querySelectorAll("input[name=wd]:checked")].map((node) => Number(node.value));
  return {
    duration_sec: duration === "" ? null : Number(duration),
    start_date: data.get("start_date") || null,
    end_date: data.get("end_date") || null,
    window_start: data.get("window_start") || null,
    window_end: data.get("window_end") || null,
    weekdays: days,
  };
}

async function onSubmit(event) {
  const form = event.target.closest("form[data-form]");
  if (!form) return;
  event.preventDefault();
  const kind = form.dataset.form;
  const submit = form.querySelector("button[type=submit]");
  if (submit) submit.disabled = true;
  try {
    if (kind === "login") {
      await api("/api/login", { method: "POST", body: { password: new FormData(form).get("password") } });
      state.me = await api("/api/me");
      state.error = "";
      if (!location.hash || location.hash === "#") location.hash = "#/";
      else await loadRoute();
      return;
    }
    if (kind === "create-playlist") {
      const created = await api("/api/playlists", { method: "POST", body: { name: new FormData(form).get("name") } });
      location.hash = `#/playlists/${created.id}`;
      return;
    }
    if (kind === "create-screen") {
      const data = new FormData(form);
      const created = await api("/api/screens", { method: "POST", body: { id: data.get("id"), name: data.get("name") } });
      location.hash = `#/screens/${created.id}`;
      return;
    }
    if (kind === "playlist") {
      const data = new FormData(form);
      await api(`/api/playlists/${state.param}`, {
        method: "PUT",
        body: {
          name: data.get("name"),
          enabled: data.get("enabled") === "on",
          exclusive: data.get("exclusive") === "on",
          priority: Number(data.get("priority") || 0),
          start_date: data.get("start_date") || null,
          end_date: data.get("end_date") || null,
          screen_ids: [...form.querySelectorAll("input[name=screen]:checked")].map((node) => node.value),
        },
      });
      await loadRoute();
      flash("排期已保存");
      return;
    }
    if (kind === "item") {
      await api(`/api/items/${form.dataset.id}`, { method: "PUT", body: itemBody(form) });
      await loadRoute();
      flash("这条内容已保存");
      return;
    }
    if (kind === "add-item") {
      const mediaId = new FormData(form).get("media_id");
      await api(`/api/playlists/${state.param}/items`, {
        method: "POST",
        body: { media_id: mediaId, duration_sec: null, weekdays: [0, 1, 2, 3, 4, 5, 6] },
      });
      await loadRoute();
      flash("已加入排期");
      return;
    }
    if (kind === "screen") {
      const data = new FormData(form);
      state.data = await api(`/api/screens/${state.param}`, {
        method: "PUT",
        body: {
          name: data.get("name"),
          tv_ip: data.get("tv_ip"),
          mac: data.get("mac"),
          adb_port: Number(data.get("adb_port") || 5555),
          wol_enabled: data.get("wol_enabled") === "on",
          adb_sleep_enabled: data.get("adb_sleep_enabled") === "on",
          adb_wake_enabled: data.get("adb_wake_enabled") === "on",
          blackout_enabled: data.get("blackout_enabled") === "on",
          notes: data.get("notes") || "",
        },
      });
      state.error = "";
      render();
      flash("屏幕已保存");
      return;
    }
    if (kind === "schedule") {
      state.data = await api(`/api/screens/${state.param}/schedule`, {
        method: "PUT",
        body: { days: formDays(form) },
      });
      state.error = "";
      render();
      flash("开关机时间已保存");
    }
  } catch (error) {
    showError(error.message);
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function confirmBox(text, okLabel) {
  const dialog = document.querySelector("#confirm");
  document.querySelector("#confirm-text").textContent = text;
  document.querySelector("#confirm-ok").textContent = okLabel || "删除";
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "ok"), { once: true });
  });
}

async function onClick(event) {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const action = button.dataset.action;
  try {
    if (action === "logout") {
      await api("/api/logout", { method: "POST", body: {} });
      state.me = null;
      state.data = null;
      state.error = "";
      render();
      return;
    }
    if (action === "fill-hours") {
      const form = button.closest("form");
      for (let weekday = 0; weekday < 7; weekday += 1) {
        form.querySelector(`[name=enabled-${weekday}]`).checked = true;
        form.querySelector(`[name=on-${weekday}]`).value = "09:00";
        form.querySelector(`[name=off-${weekday}]`).value = "18:00";
      }
      return;
    }
    if (action === "delete-media") {
      const ok = await confirmBox(`删除「${button.dataset.name}」？已在排期里的素材删不掉。`, "删除");
      if (!ok) return;
      await api(`/api/media/${button.dataset.id}`, { method: "DELETE" });
      await loadRoute();
      flash("已删除");
      return;
    }
    if (action === "delete-item") {
      await api(`/api/items/${button.dataset.id}`, { method: "DELETE" });
      await loadRoute();
      return;
    }
    if (action === "delete-playlist") {
      const ok = await confirmBox("删除这条排期？里面的播出条目会一起去掉，素材还在。", "删除排期");
      if (!ok) return;
      await api(`/api/playlists/${state.param}`, { method: "DELETE" });
      location.hash = "#/playlists";
      return;
    }
    if (action === "delete-screen") {
      const ok = await confirmBox("删除这块屏幕？电视如果还在用这个编号，会收不到排期。", "删除屏幕");
      if (!ok) return;
      await api(`/api/screens/${state.param}`, { method: "DELETE" });
      location.hash = "#/screens";
      return;
    }
    if (action === "move") {
      const ids = state.data.items.map((item) => item.id);
      const index = ids.indexOf(button.dataset.id);
      const next = index + Number(button.dataset.dir);
      if (index < 0 || next < 0 || next >= ids.length) return;
      const swap = ids[index];
      ids[index] = ids[next];
      ids[next] = swap;
      await api(`/api/playlists/${state.param}/reorder`, { method: "POST", body: { ids } });
      await loadRoute();
      return;
    }
    if (action === "power" || action === "probe") {
      button.disabled = true;
      const path = action === "probe"
        ? `/api/screens/${state.param}/probe`
        : `/api/screens/${state.param}/power`;
      const body = action === "probe" ? {} : { action: button.dataset.power };
      const result = await api(path, { method: "POST", body });
      state.data = result.detail || result;
      state.error = "";
      render();
      if (result.pending) {
        flash("已开始执行。完成后这张卡片会写上每一步用了多少毫秒。");
        watchPower(state.param, button.dataset.power);
        return;
      }
      const line = (result.results || []).map((item) => item.message).filter(Boolean).join(" ");
      flash(line || (action === "probe" ? "探测完成" : "已执行"));
    }
  } catch (error) {
    showError(error.message);
    button.disabled = false;
  }
}

function watchPower(screenId, action) {
  const diagKey = action === "wakeup" ? "adb_wakeup" : "adb_sleep";
  const started = Date.now();
  window.clearInterval(powerTimer);
  powerTimer = window.setInterval(async () => {
    if (Date.now() - started > 60000) {
      window.clearInterval(powerTimer);
      flash("一分钟还没有确认结果。刷新页面可以看记录里的每步耗时。");
      return;
    }
    try {
      const detail = await api(`/api/screens/${screenId}`);
      const row = (detail.diagnostics || {})[diagKey];
      if (!row || row.status === "running" || row.status === "pending") return;
      window.clearInterval(powerTimer);
      if (state.view === "screen" && state.param === screenId) {
        state.data = detail;
        state.error = "";
        render();
      }
      flash(row.detail || "已完成");
    } catch (error) {
      window.clearInterval(powerTimer);
      showError(error.message);
    }
  }, 1500);
}

async function uploadList(fileList) {
  const files = [...fileList];
  if (!files.length) return;
  const status = document.querySelector("#upload-status");
  for (let index = 0; index < files.length; index += 1) {
    const file = files[index];
    try {
      await uploadFile(file, (percent) => {
        if (status) status.textContent = `正在上传 ${file.name}（${index + 1}/${files.length}）${percent}%`;
      });
    } catch (error) {
      if (status) status.textContent = `${file.name}：${error.message}`;
      showError(error.message);
      return;
    }
  }
  await loadRoute();
  flash(files.length > 1 ? `已上传 ${files.length} 个文件` : "上传完成");
}

document.addEventListener("DOMContentLoaded", async () => {
  document.body.addEventListener("submit", onSubmit);
  document.body.addEventListener("click", onClick);
  document.body.addEventListener("change", (event) => {
    if (event.target && event.target.id === "file") uploadList(event.target.files);
  });
  document.body.addEventListener("dragover", (event) => {
    if (event.target.closest && event.target.closest("#drop")) event.preventDefault();
  });
  document.body.addEventListener("drop", (event) => {
    const zone = event.target.closest && event.target.closest("#drop");
    if (!zone) return;
    event.preventDefault();
    uploadList(event.dataTransfer.files);
  });
  window.addEventListener("hashchange", () => { loadRoute(); });
  try { state.health = await api("/api/health"); } catch { state.health = null; }
  try { state.me = await api("/api/me"); } catch { state.me = null; }
  if (!location.hash) location.hash = "#/";
  else await loadRoute();
});
