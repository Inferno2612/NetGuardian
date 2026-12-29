const { invoke } = window.__TAURI__.core;

const TRASH_SVG = '<svg viewBox="0 0 24 24"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10 11v6M14 11v6"/></svg>';

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function avatarFor(name) {
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) % 360;
  const letter = esc((name.trim()[0] || "?").toUpperCase());
  return `<span class="avatar" style="background:linear-gradient(145deg,hsl(${h} 55% 48%),hsl(${(h + 40) % 360} 55% 38%))">${letter}</span>`;
}

// ---------- Вкладки ----------
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`panel-${btn.dataset.tab}`).classList.add("active");
    // canvas внутри скрытой вкладки имеет нулевой размер — пересчитываем при показе
    if (btn.dataset.tab === "dashboard") chart._resize();
  });
});

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 3500);
}

// ---------- VPN-статус ----------
const $ = (id) => document.getElementById(id);

async function refreshVpnStatus() {
  let status;
  try {
    status = await invoke("get_vpn_status");
  } catch (e) {
    console.error(e);
    return;
  }
  const adapter = status.matched_adapter ? status.matched_adapter.name : "";
  let mode = "unknown";
  if (status.state === "Connected") mode = "on";
  else if (status.state === "Disconnected") mode = "off";
  document.body.dataset.vpn = mode;

  const texts = {
    on: {
      title: "VPN подключён",
      sub: "Трафик идёт через VPN, приложения из списка блокировки работают.",
      line: "Трафик защищён — <b>VPN подключён</b>",
    },
    off: {
      title: "VPN отключён",
      sub: "Приложения из списка блокировки закрываются, пока VPN выключен.",
      line: "Вы без защиты — <b>VPN отключён</b>",
    },
    unknown: {
      title: "Статус неизвестен",
      sub: "VPN-адаптер не найден. Проверьте вкладку «Настройки → Сетевые адаптеры».",
      line: "<b>Не удалось определить VPN</b>",
    },
  }[mode];

  $("heroTitle").textContent = texts.title;
  $("heroSub").textContent = texts.sub;
  $("heroLine").innerHTML = texts.line;
  $("chipAdapter").textContent = `Адаптер: ${adapter || "—"}`;
  $("dockTitle").textContent = `VPN: ${mode === "on" ? "подключён" : mode === "off" ? "отключён" : "неизвестно"}`;
  $("dockSub").textContent = adapter ? `${adapter} · метод: ${status.method}` : `метод: ${status.method}`;
}

// ---------- Трафик ----------
const ifaceSelect = $("ifaceSelect");
const chart = new SpeedChart($("trafficChart"));
let currentIface = null;

function fmtBps(bitsPerSec) {
  let v = bitsPerSec;
  const units = ["бит/с", "Кбит/с", "Мбит/с", "Гбит/с"];
  let i = 0;
  while (Math.abs(v) >= 1000 && i < units.length - 1) { v /= 1000; i++; }
  return `${v.toFixed(1)} ${units[i]}`;
}

function fmtBytes(n) {
  let v = n;
  const units = ["Б", "КБ", "МБ", "ГБ", "ТБ"];
  let i = 0;
  while (Math.abs(v) >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(1)} ${units[i]}`;
}

async function loadInterfaces() {
  const ifaces = await invoke("traffic_interfaces");
  const prev = ifaceSelect.value;
  ifaceSelect.innerHTML = "";
  ifaces.forEach((name) => {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    ifaceSelect.appendChild(opt);
  });
  if (ifaces.includes(prev)) ifaceSelect.value = prev;
  currentIface = ifaceSelect.value || null;
}

ifaceSelect.addEventListener("change", () => { currentIface = ifaceSelect.value; });

async function trafficTick() {
  try {
    await invoke("traffic_sample");
    if (!currentIface) {
      await loadInterfaces();
      if (!currentIface) return;
    }
    const snap = await invoke("traffic_snapshot", { interface: currentIface });
    const down = snap.series.map((s) => s.down_bps * 8);
    const up = snap.series.map((s) => s.up_bps * 8);
    chart.setData(down, up);

    const last = snap.series[snap.series.length - 1];
    const d = fmtBps(last ? last.down_bps * 8 : 0);
    const u = fmtBps(last ? last.up_bps * 8 : 0);
    $("curDown").textContent = d;
    $("curUp").textContent = u;
    $("dockDown").textContent = d;
    $("dockUp").textContent = u;
    $("hourRecv").textContent = fmtBytes(snap.last_hour_recv);
    $("hourSent").textContent = fmtBytes(snap.last_hour_sent);
    $("bootRecv").textContent = fmtBytes(snap.since_boot_recv);
    $("bootSent").textContent = fmtBytes(snap.since_boot_sent);
  } catch (e) {
    console.error(e);
  }
}

// ---------- "Как меня видят" ----------
$("refreshIp").addEventListener("click", async () => {
  const body = $("ipBody");
  body.innerHTML = `<p class="muted">Загрузка…</p>`;
  try {
    const info = await invoke("get_public_ip");
    const rows = [
      ["Страна", info.country],
      ["Регион", info.region],
      ["Город", info.city],
      ["Провайдер", info.isp],
      ["Организация", info.org],
      ["AS", info.asn],
      ["Часовой пояс", info.timezone],
    ];
    body.innerHTML =
      `<div class="ip-hero">${esc(info.ip)}</div>` +
      `<div class="kv-grid">${rows.map(([k, v]) => `<div class="kv"><span>${k}</span><b>${esc(v || "—")}</b></div>`).join("")}</div>`;
  } catch (e) {
    body.innerHTML = `<p class="muted">Ошибка: ${esc(e)}</p>`;
  }
});

// ---------- Измерение скорости ----------
const speedTest = {
  running: false,
  endpoints: [],
  selected: "auto",
  activeEndpoint: null,
  hasResult: false,
};

const SPEEDTEST_DEFAULT_NOTE = "Тест расходует трафик: ориентировочно до 48 МБ на загрузку и 24 МБ на отдачу. Скачанные данные не записываются на диск.";

function speedtestEndpoint(id) {
  return speedTest.endpoints.find((endpoint) => endpoint.id === id) || null;
}

function renderSpeedtestServer() {
  const active = speedtestEndpoint(speedTest.activeEndpoint);
  const selected = speedtestEndpoint(speedTest.selected);
  if (active && (speedTest.running || speedTest.hasResult)) {
    $("speedtestServerName").textContent = speedTest.selected === "auto" ? `Авто: ${active.location}` : active.location;
    $("speedtestServerMeta").textContent = active.provider;
  } else if (selected) {
    $("speedtestServerName").textContent = selected.location;
    $("speedtestServerMeta").textContent = selected.provider;
  } else {
    $("speedtestServerName").textContent = "Автоматически";
    $("speedtestServerMeta").textContent = "Выберу сервер с минимальным ping";
  }
}

function setSpeedtestStatus(text, kind = "") {
  const chip = $("speedtestState");
  chip.textContent = text;
  chip.className = `chip${kind ? ` ${kind}` : ""}`;
}

function speedtestNumber(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return Number(value) >= 100 ? Number(value).toFixed(0) : Number(value).toFixed(1);
}

function clearSpeedtestMetrics() {
  speedTest.activeEndpoint = null;
  speedTest.hasResult = false;
  $("speedtestPing").textContent = "—";
  $("speedtestJitter").textContent = "мс · jitter —";
  $("speedtestDownload").textContent = "—";
  $("speedtestUpload").textContent = "—";
  $("speedtestProgressBar").style.width = "0%";
  $("speedtestPercent").textContent = "0%";
}

function setSpeedtestRunning(running) {
  speedTest.running = running;
  $("speedtestEndpoint").disabled = running;
  $("speedtestStart").disabled = running;
  $("speedtestStart").textContent = running ? "Измерение…" : "Измерить скорость";
  $("speedtestCancel").hidden = !running;
  $("speedtestCancel").disabled = false;
  $("speedtestCancel").textContent = "Отменить";
  $("speedtestProgress").hidden = !running && !speedTest.hasResult;
  renderSpeedtestServer();
}

function renderSpeedtestProgress(event) {
  speedTest.activeEndpoint = event.endpoint_id || speedTest.activeEndpoint;
  $("speedtestStage").textContent = event.message || "Измерение…";
  const percent = Math.max(0, Math.min(100, Number(event.percent) || 0));
  $("speedtestPercent").textContent = `${percent}%`;
  $("speedtestProgressBar").style.width = `${percent}%`;
  if (event.ping_ms !== null && event.ping_ms !== undefined) {
    $("speedtestPing").textContent = speedtestNumber(event.ping_ms);
  }
  if (event.jitter_ms !== null && event.jitter_ms !== undefined) {
    $("speedtestJitter").textContent = `мс · jitter ${speedtestNumber(event.jitter_ms)}`;
  }
  if (event.download_mbps !== null && event.download_mbps !== undefined) {
    $("speedtestDownload").textContent = speedtestNumber(event.download_mbps);
  }
  if (event.upload_mbps !== null && event.upload_mbps !== undefined) {
    $("speedtestUpload").textContent = speedtestNumber(event.upload_mbps);
  }
  renderSpeedtestServer();
}

async function loadSpeedtest() {
  const [endpoints, cfg] = await Promise.all([
    invoke("speedtest_list_endpoints"),
    invoke("get_config"),
  ]);
  speedTest.endpoints = endpoints;
  speedTest.selected = cfg.speedtest_endpoint || "auto";
  const select = $("speedtestEndpoint");
  select.innerHTML = '<option value="auto">Автоматически · минимальный ping</option>';
  endpoints.forEach((endpoint) => {
    const option = document.createElement("option");
    option.value = endpoint.id;
    option.textContent = `${endpoint.location} — ${endpoint.provider.replace(" · LibreSpeed", "")}`;
    select.appendChild(option);
  });
  if (speedTest.selected !== "auto" && !speedtestEndpoint(speedTest.selected)) {
    speedTest.selected = "auto";
    await invoke("speedtest_set_endpoint", { endpointId: "auto" });
  }
  select.value = speedTest.selected;
  renderSpeedtestServer();
}

$("speedtestEndpoint").addEventListener("change", async (event) => {
  const previous = speedTest.selected;
  speedTest.selected = event.target.value;
  clearSpeedtestMetrics();
  $("speedtestProgress").hidden = true;
  $("speedtestNote").textContent = SPEEDTEST_DEFAULT_NOTE;
  setSpeedtestStatus("Готов к измерению");
  renderSpeedtestServer();
  try {
    await invoke("speedtest_set_endpoint", { endpointId: speedTest.selected });
  } catch (error) {
    speedTest.selected = previous;
    event.target.value = previous;
    renderSpeedtestServer();
    toast("Не удалось сохранить сервер: " + error);
  }
});

$("speedtestStart").addEventListener("click", async () => {
  if (speedTest.running) return;
  clearSpeedtestMetrics();
  setSpeedtestRunning(true);
  setSpeedtestStatus("Измерение", "busy");
  $("speedtestStage").textContent = "Подготовка…";
  $("speedtestNote").textContent = "Не закрывайте NetGuardian: тест можно отменить в любой момент.";
  try {
    const report = await invoke("speedtest_start");
    speedTest.activeEndpoint = report.endpoint.id;
    speedTest.hasResult = true;
    $("speedtestPing").textContent = speedtestNumber(report.ping_ms);
    $("speedtestJitter").textContent = `мс · jitter ${speedtestNumber(report.jitter_ms)}`;
    $("speedtestDownload").textContent = speedtestNumber(report.download_mbps);
    $("speedtestUpload").textContent = speedtestNumber(report.upload_mbps);
    $("speedtestProgressBar").style.width = "100%";
    $("speedtestPercent").textContent = "100%";
    $("speedtestStage").textContent = "Измерение завершено";
    setSpeedtestStatus("Готово", "ok");
    $("speedtestNote").textContent = `${report.endpoint.location} · ${report.endpoint.provider}. Получено ${(report.downloaded_bytes / 1e6).toFixed(1)} МБ, отправлено ${(report.uploaded_bytes / 1e6).toFixed(1)} МБ. Это скорость до выбранного ресурса через текущий маршрут, а не абсолютный предел всего интернет-канала.`;
  } catch (error) {
    const message = String(error);
    const cancelled = message.toLowerCase().includes("отмен");
    setSpeedtestStatus(cancelled ? "Отменено" : "Ошибка", cancelled ? "" : "bad");
    $("speedtestNote").textContent = cancelled
      ? "Измерение остановлено. Частичные результаты не сохранены."
      : `Не удалось завершить измерение: ${message}. Попробуйте другой сервер из списка.`;
    if (!cancelled) toast("Ошибка измерения: " + message);
  } finally {
    setSpeedtestRunning(false);
  }
});

$("speedtestCancel").addEventListener("click", async () => {
  const button = $("speedtestCancel");
  button.disabled = true;
  button.textContent = "Останавливаю…";
  try {
    await invoke("speedtest_cancel");
  } catch (error) {
    button.disabled = false;
    button.textContent = "Отменить";
    toast("Не удалось отменить измерение: " + error);
  }
});

window.__TAURI__.event.listen("speedtest-progress", (event) => {
  renderSpeedtestProgress(event.payload);
});

// ---------- Сайты ----------
const sitesList = $("sitesList");

function statusBadge(isUp) {
  if (isUp === null || isUp === undefined) return `<span class="badge unknown">ожидание</span>`;
  return isUp ? `<span class="badge up">доступен</span>` : `<span class="badge down">недоступен</span>`;
}

async function refreshSites() {
  const sites = await invoke("sites_list");
  if (sites.length === 0) {
    sitesList.innerHTML = `<div class="empty">Сайтов пока нет — добавьте первый выше.</div>`;
    return;
  }
  sitesList.innerHTML = "";
  sites.forEach((s) => {
    const row = document.createElement("div");
    row.className = "row row-sites";
    const checked = s.last_checked ? new Date(s.last_checked * 1000).toLocaleTimeString("ru-RU") : "—";
    row.innerHTML = `
      <span class="cell-main">${avatarFor(s.url.replace(/^https?:\/\//, ""))}<span class="t" title="${esc(s.url)}">${esc(s.url.replace(/^https?:\/\//, ""))}</span></span>
      <span>${statusBadge(s.is_up)}</span>
      <span class="cell-dim">${s.status_code ?? "—"}</span>
      <span class="cell-dim">${s.response_ms ? s.response_ms.toFixed(0) + " мс" : "—"}</span>
      <span class="cell-dim">${checked}</span>
      <button class="btn icon danger-hover" title="Удалить" data-remove="${esc(s.url)}">${TRASH_SVG}</button>`;
    sitesList.appendChild(row);
  });
  sitesList.querySelectorAll("[data-remove]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await invoke("sites_remove", { url: btn.dataset.remove });
      refreshSites();
    });
  });
}

async function addSite() {
  const input = $("siteUrlInput");
  const url = input.value.trim();
  if (!url) return;
  const ok = await invoke("sites_add", { url });
  if (!ok) {
    toast("Такой адрес уже в списке или он указан неверно");
    return;
  }
  input.value = "";
  await refreshSites();
  // сразу проверяем новый сайт, не дожидаясь планового таймера
  invoke("sites_tick").then(refreshSites).catch(console.error);
}
$("addSiteBtn").addEventListener("click", addSite);
$("siteUrlInput").addEventListener("keydown", (e) => { if (e.key === "Enter") addSite(); });

// ---------- Настройки ----------
const chkAutostart = $("chkAutostart");

async function loadSettings() {
  const [autostart, version] = await Promise.all([
    invoke("is_autostart_set"),
    invoke("get_app_version"),
  ]);
  chkAutostart.checked = autostart;
  $("appVersion").textContent = version;
}

chkAutostart.addEventListener("change", async () => {
  await invoke("set_autostart", { enable: chkAutostart.checked });
  toast(chkAutostart.checked ? "Автозапуск включён" : "Автозапуск выключен");
});

$("checkUpdates").addEventListener("click", async () => {
  const button = $("checkUpdates");
  button.disabled = true;
  try {
    await invoke("open_releases");
    toast("Страница релизов открыта в браузере");
  } catch (error) {
    toast("Не удалось открыть обновления: " + error);
  } finally {
    button.disabled = false;
  }
});

$("showAdapters").addEventListener("click", async () => {
  const list = $("adaptersList");
  list.innerHTML = `<div class="empty">Загрузка…</div>`;
  try {
    const adapters = await invoke("list_adapters");
    list.innerHTML = `<div class="row row-adapters head"><span>Имя</span><span>Описание</span><span>Статус</span></div>`;
    adapters.forEach((a) => {
      const row = document.createElement("div");
      row.className = "row row-adapters";
      row.innerHTML = `
        <span class="cell-dim" style="color:var(--text)" title="${esc(a.name)}">${esc(a.name)}</span>
        <span class="cell-dim" title="${esc(a.description)}">${esc(a.description)}</span>
        <span>${a.is_up ? '<span class="badge up">активен</span>' : '<span class="badge down">неактивен</span>'}</span>`;
      list.appendChild(row);
    });
  } catch (e) {
    list.innerHTML = `<div class="empty">Ошибка: ${esc(e)}</div>`;
  }
});

// ---------- Блокировка приложений ----------
const appsList = $("appsList");
const adminHint = $("adminHint");

async function refreshAdminHint() {
  const isAdmin = await invoke("is_admin");
  if (isAdmin) {
    adminHint.innerHTML = `<span class="chip ok">Запущено от администратора</span> IFEO и WFP доступны.`;
  } else {
    adminHint.innerHTML = `<span class="chip bad">Без прав администратора</span> IFEO и WFP недоступны. <button class="btn" id="relaunchAdminBtn" style="margin-left:6px">Перезапустить от администратора</button>`;
    $("relaunchAdminBtn").addEventListener("click", async () => {
      try {
        await invoke("relaunch_as_admin");
        toast("Подтвердите запрос UAC, затем закройте это окно");
      } catch (e) {
        toast("Не удалось перезапустить: " + e);
      }
    });
  }
}

async function refreshApps() {
  const apps = await invoke("blocked_apps_list");
  refreshClaudeProfileStatus(apps);
  renderClaudeAutomationStatus(apps);
  const active = apps.filter((a) => a.enabled).length;
  $("chipApps").textContent = `Под блокировкой: ${active}`;
  $("appsCount").textContent = apps.length ? `Всего: ${apps.length}, активно: ${active}` : "";

  if (apps.length === 0) {
    appsList.innerHTML = `<div class="empty">Список пуст. Добавьте приложение, которое нельзя запускать без VPN.</div>`;
    return;
  }
  appsList.innerHTML = `<div class="row row-apps head"><span>Приложение</span><span>Файл</span><span>Простая</span><span>Надёжная</span><span title="Сетевой карантин Windows Filtering Platform">WFP</span><span></span></div>`;
  apps.forEach((a) => {
    const row = document.createElement("div");
    row.className = "row row-apps";
    row.innerHTML = `
      <span class="cell-main">${avatarFor(a.display_name)}<span class="t">${esc(a.display_name)}</span></span>
      <span class="cell-dim">${esc(a.exe_name)}</span>
      <label class="switch"><input type="checkbox" data-toggle="${esc(a.exe_name)}" ${a.enabled ? "checked" : ""} /><span></span></label>
      <label class="switch"><input type="checkbox" data-ifeo="${esc(a.exe_name)}" ${a.ifeo_enabled ? "checked" : ""} /><span></span></label>
      <label class="switch" title="Сетевой карантин при отключении VPN"><input type="checkbox" data-wfp="${esc(a.exe_name)}" ${a.wfp_enabled ? "checked" : ""} /><span></span></label>
      <button class="btn icon danger-hover" title="Удалить" data-remove-app="${esc(a.exe_name)}">${TRASH_SVG}</button>`;
    appsList.appendChild(row);
  });

  appsList.querySelectorAll("[data-toggle]").forEach((chk) => {
    chk.addEventListener("change", async () => {
      await invoke("blocked_apps_set_enabled", { exeName: chk.dataset.toggle, enabled: chk.checked });
      refreshApps();
    });
  });

  appsList.querySelectorAll("[data-ifeo]").forEach((chk) => {
    chk.addEventListener("change", async () => {
      try {
        if (chk.checked) {
          await invoke("blocked_apps_enable_ifeo", { exeName: chk.dataset.ifeo });
          toast("Надёжная блокировка включена");
        } else {
          await invoke("blocked_apps_disable_ifeo", { exeName: chk.dataset.ifeo });
          toast("Надёжная блокировка выключена");
        }
      } catch (e) {
        chk.checked = !chk.checked;
        toast(String(e));
      }
    });
  });

  appsList.querySelectorAll("[data-wfp]").forEach((chk) => {
    chk.addEventListener("change", async () => {
      try {
        await invoke("blocked_apps_set_wfp", { exeName: chk.dataset.wfp, enabled: chk.checked });
        toast(chk.checked
          ? "WFP-карантин настроен: правила активируются при отключении VPN"
          : "WFP-карантин выключен");
        refreshApps();
      } catch (e) {
        chk.checked = !chk.checked;
        toast(String(e));
      }
    });
  });

  appsList.querySelectorAll("[data-remove-app]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await invoke("blocked_apps_remove", { exeName: btn.dataset.removeApp });
      refreshApps();
    });
  });
}

async function addApp() {
  const exeInput = $("appExeInput");
  const nameInput = $("appDisplayInput");
  const exeName = exeInput.value.trim();
  const displayName = nameInput.value.trim() || exeName;
  if (!exeName) return;
  try {
    await invoke("blocked_apps_add", { exeName, displayName });
    exeInput.value = "";
    nameInput.value = "";
    refreshApps();
  } catch (e) {
    toast(String(e));
  }
}
$("addAppBtn").addEventListener("click", addApp);
$("appDisplayInput").addEventListener("keydown", (e) => { if (e.key === "Enter") addApp(); });
$("appExeInput").addEventListener("keydown", (e) => { if (e.key === "Enter") addApp(); });

// ---------- Диагностика и полное завершение Claude ----------
let claudeRunningSnapshot = null;
let claudeClosedSnapshot = null;
let claudeAdvancedSnapshot = null;
let claudeAdvancedBusy = false;
const claudeAutomation = { onStartup: true, intervalMinutes: 15, wfpReady: false };

function claudeTriggerLabel(trigger) {
  if (trigger === "startup") return "при запуске NetGuardian";
  if (trigger === "schedule") return "по расписанию";
  return "вручную";
}

function setClaudeAdvancedBusy(busy, trigger = "manual") {
  claudeAdvancedBusy = busy;
  const button = $("claudeAdvancedScan");
  [$("claudeScanRunning"), $("claudeScanClosed"), button].forEach((item) => { item.disabled = busy; });
  button.textContent = busy ? "Наблюдение 15 с…" : "Глубокий снимок · наблюдение 15 с";
  if (busy) {
    $("claudeAdvancedMeta").textContent = `Наблюдение · ${claudeTriggerLabel(trigger)}`;
    $("claudeAdvancedResults").innerHTML = '<div class="empty">Идёт read-only-наблюдение. Можно обычно пользоваться Claude или закрыть его крестиком.</div>';
  }
}

function renderClaudeAutomationStatus(apps = null) {
  if (apps) {
    claudeAutomation.wfpReady = apps.some((app) =>
      claudeName(app.exe_name) === "claude.exe" && app.enabled && app.wfp_enabled
    );
  }
  const parts = [];
  if (claudeAutomation.onStartup) parts.push("при запуске");
  if (claudeAutomation.intervalMinutes > 0) {
    const suffix = claudeAutomation.intervalMinutes === 60 ? "раз в час" : `раз в ${claudeAutomation.intervalMinutes} мин`;
    parts.push(suffix);
  }
  const schedule = parts.length ? parts.join(" и ") : "автоматические снимки выключены";
  $("claudeAutomationStatus").textContent = claudeAutomation.wfpReady
    ? `WFP для Claude включён: ${schedule}. Результат не меняет правила блокировки.`
    : `Автоматика настроена (${schedule}), но ожидает включения блокировки и WFP для Claude.`;
}

async function loadClaudeAutomationSettings() {
  const cfg = await invoke("get_config");
  claudeAutomation.onStartup = cfg.claude_snapshot_on_startup;
  claudeAutomation.intervalMinutes = Number(cfg.claude_snapshot_interval_minutes);
  $("claudeSnapshotOnStartup").checked = claudeAutomation.onStartup;
  $("claudeSnapshotInterval").value = String(claudeAutomation.intervalMinutes);
  renderClaudeAutomationStatus(cfg.blocked_apps);
}

async function saveClaudeAutomationSettings() {
  const startup = $("claudeSnapshotOnStartup");
  const interval = $("claudeSnapshotInterval");
  startup.disabled = true;
  interval.disabled = true;
  try {
    await invoke("claude_set_snapshot_automation", {
      onStartup: startup.checked,
      intervalMinutes: Number(interval.value),
    });
    claudeAutomation.onStartup = startup.checked;
    claudeAutomation.intervalMinutes = Number(interval.value);
    renderClaudeAutomationStatus();
    toast("Настройки автоматической диагностики сохранены");
  } catch (e) {
    toast("Не удалось сохранить настройки: " + e);
    await loadClaudeAutomationSettings();
  } finally {
    startup.disabled = false;
    interval.disabled = false;
  }
}

$("claudeSnapshotOnStartup").addEventListener("change", saveClaudeAutomationSettings);
$("claudeSnapshotInterval").addEventListener("change", saveClaudeAutomationSettings);

function claudeSnapshot() {
  return claudeClosedSnapshot || claudeRunningSnapshot;
}

function claudeName(name) {
  return String(name || "").trim().toLowerCase().replace(/\.exe$/, "") + ".exe";
}

function claudeTime(snapshot) {
  return snapshot ? new Date(snapshot.captured_at * 1000).toLocaleTimeString("ru-RU") : "—";
}

function renderClaudeDiagnostic() {
  const snapshot = claudeSnapshot();
  const summary = $("claudeDiagSummary");
  const list = $("claudeComponents");
  if (!snapshot) return;

  const chips = [];
  if (claudeRunningSnapshot) {
    chips.push(`<span class="chip">Запущен: ${claudeRunningSnapshot.processes.length} процессов · ${claudeTime(claudeRunningSnapshot)}</span>`);
  }
  if (claudeClosedSnapshot) {
    chips.push(`<span class="chip">После крестика: ${claudeClosedSnapshot.processes.length} процессов · ${claudeTime(claudeClosedSnapshot)}</span>`);
  }
  if (snapshot.package) {
    chips.push(`<span class="chip">Claude ${esc(snapshot.package.version)}</span>`);
  }
  summary.innerHTML = chips.join("");

  const rows = [`
    <div class="row claude-component-head head">
      <span>Вкл.</span><span>Компонент</span><span>Тип</span><span>PID</span><span>Путь</span>
    </div>`];

  const processes = [...snapshot.processes].sort((a, b) => {
    if (a.relation !== b.relation) return a.relation === "core" ? -1 : 1;
    return a.name.localeCompare(b.name) || a.process_id - b.process_id;
  });

  processes.forEach((p) => {
    const core = p.relation === "core";
    const required = claudeName(p.name) === "claude.exe";
    rows.push(`
      <div class="row claude-component">
        <input type="checkbox" ${core ? "data-claude-core" : "data-claude-helper"}
          value="${esc(claudeName(p.name))}" checked ${required ? "disabled" : ""}
          title="${core ? "Корневой процесс" : "Помощник включается только как потомок Claude"}" />
        <span class="cell-dim" style="color:var(--text)">${esc(p.name)}</span>
        <span>${core ? '<span class="badge up">ядро</span>' : '<span class="badge unknown">потомок</span>'}</span>
        <span class="cell-dim">${p.process_id}</span>
        <span class="cell-dim path" title="${esc(p.executable_path || "Путь недоступен")}">${esc(p.executable_path || "Путь недоступен")}</span>
      </div>`);
  });

  snapshot.services.forEach((service) => {
    rows.push(`
      <div class="row claude-component">
        <span></span>
        <span class="cell-dim" style="color:var(--text)">${esc(service.name)}</span>
        <span><span class="badge ${service.state === "running" ? "down" : "unknown"}">${esc(service.state)}</span></span>
        <span class="cell-dim">${service.process_id || "—"}</span>
        <span class="cell-dim path">Служба Windows</span>
      </div>`);
  });

  if (!processes.length && !snapshot.services.length) {
    rows.push(`<div class="empty">Активные компоненты Claude не найдены.</div>`);
  }
  list.innerHTML = rows.join("");

  const serviceToggle = $("claudeIncludeService");
  serviceToggle.disabled = snapshot.services.length === 0;
  serviceToggle.checked = snapshot.services.length > 0;

  const warnings = [...snapshot.warnings];
  snapshot.virtual_machines.forEach((vm) => warnings.push(`HCS: ${vm}`));
  if (warnings.length) {
    $("claudeActionResult").textContent = warnings.join("\n");
  }
  $("claudeSaveProfile").disabled = false;
}

function advancedRelationBadge(relation) {
  return relation === "confirmed"
    ? '<span class="badge up">подтверждено</span>'
    : '<span class="badge unknown">вероятно</span>';
}

function networkEndpoint(address, port) {
  if (!address) return "—";
  const value = String(address);
  const host = value.includes(":") && !value.startsWith("[") ? `[${value}]` : value;
  return `${host}:${port}`;
}

function renderClaudeAdvanced() {
  const box = $("claudeAdvancedResults");
  const result = claudeAdvancedSnapshot;
  if (!result) {
    $("claudeAdvancedMeta").textContent = "Ещё не запускался";
    box.innerHTML = '<div class="empty">Результат появится здесь после 15-секундного наблюдения.</div>';
    return;
  }

  $("claudeAdvancedMeta").textContent = `${claudeTime(result)} · ${claudeTriggerLabel(result.trigger)}`;
  // Старые PID из ручных снимков не должны выглядеть как текущие процессы.
  $("claudeManualSnapshots").open = false;

  const chunks = [`
    <div class="claude-summary">
      <span class="chip">Наблюдение: ${result.observation_seconds} с</span>
      <span class="chip">В начале: ${result.initial_process_count}</span>
      <span class="chip">В конце: ${result.snapshot.processes.length}</span>
      <span class="chip">Служб: ${result.services.length}</span>
      <span class="chip">Событий: ${result.launch_events.length}</span>
      <span class="chip">Соединений: ${result.connections.length}</span>
    </div>
    <p class="small">Результаты ниже только для просмотра. Они не изменяют профиль завершения и WFP.</p>`];

  if (result.services.length) {
    const cards = result.services.map((service) => {
      const required = service.required_services.length ? `Зависит от: ${service.required_services.join(", ")}` : "Зависимостей нет";
      const dependent = service.dependent_services.length ? `Зависимые: ${service.dependent_services.join(", ")}` : "Зависимых служб нет";
      return `
        <article class="claude-record">
          <div class="claude-record-head">
            <div class="claude-record-title">
              <span>${esc(service.display_name || service.name)}</span>
              <small>${esc(service.name)} · ${esc(service.state)} · ${esc(service.start_mode)}</small>
            </div>
            <div class="claude-record-tags">
              ${advancedRelationBadge(service.relation)}
              <span class="claude-pid">PID ${service.process_id || "—"}</span>
            </div>
          </div>
          <div class="claude-record-grid">
            <div class="claude-detail">
              <span class="claude-detail-label">Основание связи</span>
              <span class="claude-detail-value">${esc(service.evidence)}</span>
            </div>
            <div class="claude-detail">
              <span class="claude-detail-label">Исполняемый файл</span>
              <code>${esc(service.executable_path || "Путь недоступен")}</code>
            </div>
            <div class="claude-detail claude-detail-wide">
              <span class="claude-detail-label">Зависимости</span>
              <span class="claude-detail-value">${esc(required)}<br>${esc(dependent)}</span>
            </div>
          </div>
        </article>`;
    });
    chunks.push(`<section class="claude-advanced-section"><h3>Службы и зависимости</h3><div class="claude-records claude-advanced-list">${cards.join("")}</div></section>`);
  }

  if (result.launch_events.length) {
    const cards = result.launch_events.slice(0, 100).map((event) => `
      <article class="claude-record">
        <div class="claude-record-head">
          <div class="claude-record-title">
            <span>${esc(event.process_name)}</span>
            <small>${esc(new Date(event.observed_at * 1000).toLocaleString("ru-RU"))}</small>
          </div>
          <div class="claude-record-tags">
            ${advancedRelationBadge(event.relation)}
            <span class="claude-pid">PID ${event.process_id}</span>
          </div>
        </div>
        <div class="claude-record-grid">
          <div class="claude-detail">
            <span class="claude-detail-label">Доказательство</span>
            <span class="claude-detail-value">${esc(event.evidence)}<br>Родительский PID: ${event.parent_process_id}</span>
          </div>
          <div class="claude-detail">
            <span class="claude-detail-label">Исполняемый файл</span>
            <code>${esc(event.executable_path || "Путь недоступен: процесс мог уже завершиться")}</code>
          </div>
        </div>
      </article>`);
    chunks.push(`<section class="claude-advanced-section"><h3>События запуска</h3><div class="claude-records claude-advanced-list">${cards.join("")}</div>${result.launch_events.length > 100 ? `<p class="small">Показаны первые 100 из ${result.launch_events.length}.</p>` : ""}</section>`);
  }

  if (result.connections.length) {
    const cards = result.connections.slice(0, 100).map((connection) => `
      <article class="claude-record">
        <div class="claude-record-head">
          <div class="claude-record-title">
            <span><span class="claude-protocol">${esc(connection.protocol)}</span>${esc(connection.process_name)}</span>
            <small>PID ${connection.owner_process_id} · ${esc(connection.state)}</small>
          </div>
          <div class="claude-record-tags">${advancedRelationBadge(connection.relation)}</div>
        </div>
        <div class="claude-record-grid">
          <div class="claude-detail">
            <span class="claude-detail-label">Локальный адрес</span>
            <code>${esc(networkEndpoint(connection.local_address, connection.local_port))}</code>
          </div>
          <div class="claude-detail">
            <span class="claude-detail-label">Удалённый адрес</span>
            <code>${esc(networkEndpoint(connection.remote_address, connection.remote_port))}</code>
          </div>
        </div>
      </article>`);
    chunks.push(`<section class="claude-advanced-section"><h3>Сетевая активность связанных PID</h3><div class="claude-records claude-advanced-list">${cards.join("")}</div>${result.connections.length > 100 ? `<p class="small">Показаны первые 100 из ${result.connections.length}.</p>` : ""}</section>`);
  }

  if (!result.services.length && !result.launch_events.length && !result.connections.length) {
    chunks.push('<div class="empty">Дополнительных связанных служб, событий запуска и соединений не найдено.</div>');
  }

  const warnings = [...result.warnings, ...result.snapshot.warnings];
  result.snapshot.virtual_machines.forEach((vm) => warnings.push(`HCS: ${vm}`));
  if (warnings.length) chunks.push(`<div class="claude-action-result">${esc(warnings.join("\n"))}</div>`);
  box.innerHTML = chunks.join("");
}

function renderClaudeSnapshotHistory(entries) {
  const box = $("claudeSnapshotHistory");
  if (!entries.length) {
    box.innerHTML = '<div class="empty">Сохранённых снимков пока нет.</div>';
    return;
  }
  const cards = entries.slice(0, 20).map((entry) => {
    const status = entry.has_activity
      ? '<span class="badge down">есть активность</span>'
      : '<span class="badge up">без активности</span>';
    return `
      <article class="claude-history-entry">
        <div class="claude-history-entry-head">
          <div class="claude-record-title">
            <span>${esc(new Date(entry.captured_at * 1000).toLocaleString("ru-RU"))}</span>
            <small>${esc(claudeTriggerLabel(entry.trigger))}</small>
          </div>
          ${status}
        </div>
        <div class="claude-history-metrics">
          <span>Процессов в конце: <b>${entry.final_process_count}</b></span>
          <span>Событий запуска: <b>${entry.launch_event_count}</b></span>
          <span>Соединений: <b>${entry.connection_count}</b></span>
          <span>Активных служб: <b>${entry.running_service_count} / ${entry.service_count}</b></span>
        </div>
        <div class="claude-history-file" title="${esc(entry.file_name)}">${esc(entry.file_name)}</div>
      </article>`;
  });
  if (entries.length > 20) {
    cards.push(`<p class="small">Показаны последние 20 из ${entries.length}. Остальные JSON-файлы находятся в папке снимков.</p>`);
  }
  box.innerHTML = cards.join("");
}

async function loadClaudeSnapshotHistory() {
  const entries = await invoke("claude_snapshot_history");
  renderClaudeSnapshotHistory(entries);
}

$("claudeOpenSnapshotsFolder").addEventListener("click", async () => {
  try {
    await invoke("claude_open_snapshots_folder");
  } catch (e) {
    toast("Не удалось открыть папку: " + e);
  }
});

async function scanClaudeAdvanced() {
  if (claudeAdvancedBusy) return;
  setClaudeAdvancedBusy(true, "manual");
  try {
    claudeAdvancedSnapshot = await invoke("claude_advanced_snapshot");
    renderClaudeAdvanced();
    await loadClaudeSnapshotHistory();
    toast("Глубокий снимок готов");
  } catch (e) {
    renderClaudeAdvanced();
    toast("Ошибка глубокой диагностики: " + e);
  } finally {
    setClaudeAdvancedBusy(false);
  }
}

$("claudeAdvancedScan").addEventListener("click", scanClaudeAdvanced);

async function loadLatestClaudeAdvanced() {
  claudeAdvancedSnapshot = await invoke("claude_latest_advanced_snapshot");
  renderClaudeAdvanced();
}

window.__TAURI__.event.listen("claude-advanced-started", (event) => {
  setClaudeAdvancedBusy(true, event.payload);
});

window.__TAURI__.event.listen("claude-advanced-snapshot", async (event) => {
  claudeAdvancedSnapshot = event.payload;
  setClaudeAdvancedBusy(false);
  renderClaudeAdvanced();
  await loadClaudeSnapshotHistory();
  toast("Автоматический глубокий снимок готов");
});

window.__TAURI__.event.listen("claude-advanced-error", (event) => {
  setClaudeAdvancedBusy(false);
  renderClaudeAdvanced();
  toast("Ошибка автоматической диагностики: " + event.payload);
});

async function scanClaude(kind) {
  if (claudeAdvancedBusy) return;
  const button = kind === "running" ? $("claudeScanRunning") : $("claudeScanClosed");
  const other = kind === "running" ? $("claudeScanClosed") : $("claudeScanRunning");
  button.disabled = true;
  other.disabled = true;
  const original = button.textContent;
  button.textContent = "Сканирование…";
  try {
    const snapshot = await invoke("claude_diagnostic_snapshot");
    if (kind === "running") {
      claudeRunningSnapshot = snapshot;
      claudeClosedSnapshot = null;
    } else {
      claudeClosedSnapshot = snapshot;
    }
    $("claudeActionResult").textContent = "";
    $("claudeManualSnapshots").open = true;
    renderClaudeDiagnostic();
  } catch (e) {
    toast("Ошибка диагностики: " + e);
  } finally {
    button.textContent = original;
    button.disabled = claudeAdvancedBusy;
    other.disabled = claudeAdvancedBusy;
  }
}

$("claudeScanRunning").addEventListener("click", () => scanClaude("running"));
$("claudeScanClosed").addEventListener("click", () => scanClaude("closed"));

$("claudeSaveProfile").addEventListener("click", async () => {
  const snapshot = claudeSnapshot();
  if (!snapshot) return;
  const processNames = new Set(["claude.exe"]);
  document.querySelectorAll("[data-claude-core]:checked").forEach((input) => processNames.add(claudeName(input.value)));
  const approvedHelpers = [...document.querySelectorAll("[data-claude-helper]:checked")].map((input) => claudeName(input.value));
  const serviceNames = $("claudeIncludeService").checked && !$("claudeIncludeService").disabled ? ["CoworkVMService"] : [];
  try {
    await invoke("claude_save_profile", {
      request: {
        process_names: [...processNames],
        service_names: serviceNames,
        approved_helpers: [...new Set(approvedHelpers)],
        package_family: snapshot.package ? snapshot.package.family : null,
        kill_descendants: $("claudeIncludeDescendants").checked,
      },
    });
    toast("Индивидуальный профиль Claude сохранён и включён");
    await refreshApps();
  } catch (e) {
    toast(String(e));
  }
});

function shutdownPlanText(plan) {
  const processNames = [...new Set(plan.processes.map((p) => `${p.name} (${p.process_id})`))];
  const lines = [
    `Симуляция: процессов — ${plan.processes.length}, активных служб — ${plan.services.length}.`,
    processNames.length ? `Процессы: ${processNames.join(", ")}` : "Активные процессы профиля не найдены.",
  ];
  if (plan.services.length) lines.push(`Службы: ${plan.services.map((s) => `${s.name} [${s.state}]`).join(", ")}`);
  if (plan.requires_admin) lines.push("Для реальной остановки службы нужен запуск от администратора.");
  if (plan.warnings.length) lines.push(...plan.warnings);
  lines.push("Симуляция ничего не завершила и не остановила.");
  return lines.join("\n");
}

$("claudeSimulate").addEventListener("click", async () => {
  try {
    const plan = await invoke("claude_simulate_shutdown");
    $("claudeActionResult").textContent = shutdownPlanText(plan);
  } catch (e) {
    toast(String(e));
  }
});

$("claudeExecute").addEventListener("click", async () => {
  const confirmed = window.confirm(
    "Завершить все процессы Claude и остановить CoworkVMService по сохранённому профилю? Сохраните работу в Claude перед продолжением."
  );
  if (!confirmed) return;
  try {
    const report = await invoke("claude_execute_shutdown");
    const lines = [
      `Завершено процессов: ${report.terminated_processes.length}. Остановлено служб: ${report.stopped_services.length}.`,
      report.remaining.length ? `Осталось процессов: ${report.remaining.length}. Проверьте журнал и права администратора.` : "Контрольная проверка: процессы профиля не обнаружены.",
    ];
    if (report.errors.length) lines.push(...report.errors);
    $("claudeActionResult").textContent = lines.join("\n");
  } catch (e) {
    toast(String(e));
  }
});

function refreshClaudeProfileStatus(apps) {
  const app = apps.find((item) => claudeName(item.exe_name) === "claude.exe" && item.shutdown_profile);
  const chip = $("claudeProfileStatus");
  if (!app) {
    chip.textContent = "Профиль не сохранён";
    chip.classList.remove("ok");
    $("claudeSimulate").disabled = true;
    $("claudeExecute").disabled = true;
    return;
  }
  const profile = app.shutdown_profile;
  chip.textContent = `Профиль: ${profile.process_names.length} процесса, ${profile.service_names.length} служб`;
  chip.classList.add("ok");
  $("claudeSimulate").disabled = false;
  $("claudeExecute").disabled = false;
  $("claudeIncludeDescendants").checked = profile.kill_descendants;
}

// ---------- Блокировка доменов (временно отключена в разметке) ----------
// Разметка вкладки закомментирована в index.html; код оставлен, чтобы
// вернуть функцию, достаточно раскомментировать блок в HTML.
const domainsList = $("domainsList");
async function refreshDomains() {
  if (!domainsList) return;
  const domains = await invoke("blocked_domains_list");
  domainsList.innerHTML = "";
  domains.forEach((d) => {
    const row = document.createElement("div");
    row.className = "row";
    row.style.gridTemplateColumns = "1fr 60px 44px";
    row.innerHTML = `
      <span class="t">${esc(d.domain)}</span>
      <label class="switch"><input type="checkbox" data-toggle-domain="${esc(d.domain)}" ${d.enabled ? "checked" : ""} /><span></span></label>
      <button class="btn icon danger-hover" data-remove-domain="${esc(d.domain)}">${TRASH_SVG}</button>`;
    domainsList.appendChild(row);
  });
  domainsList.querySelectorAll("[data-toggle-domain]").forEach((chk) => {
    chk.addEventListener("change", () => invoke("blocked_domains_set_enabled", { domain: chk.dataset.toggleDomain, enabled: chk.checked }));
  });
  domainsList.querySelectorAll("[data-remove-domain]").forEach((btn) => {
    btn.addEventListener("click", async () => { await invoke("blocked_domains_remove", { domain: btn.dataset.removeDomain }); refreshDomains(); });
  });
}
if ($("addDomainBtn")) {
  $("addDomainBtn").addEventListener("click", async () => {
    const input = $("domainInput");
    const domain = input.value.trim();
    if (!domain) return;
    try { await invoke("blocked_domains_add", { domain }); input.value = ""; refreshDomains(); }
    catch (e) { toast(String(e)); }
  });
}

// ---------- Запуск ----------
async function init() {
  const steps = [loadInterfaces, loadSettings, refreshVpnStatus, refreshSites, trafficTick, refreshAdminHint, loadClaudeAutomationSettings, refreshApps, refreshDomains, loadLatestClaudeAdvanced, loadClaudeSnapshotHistory, loadSpeedtest];
  for (const step of steps) {
    try { await step(); } catch (e) { console.error(step.name, e); }
  }
  setInterval(trafficTick, 1000);
  setInterval(refreshVpnStatus, 3000);
  setInterval(async () => {
    try { await invoke("sites_tick"); await refreshSites(); } catch (e) { console.error(e); }
  }, 20000);
}

init();
