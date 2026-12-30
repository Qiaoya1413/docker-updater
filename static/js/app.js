const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];

const titles = {
  dashboard: "仪表盘",
  containers: "容器",
  history: "历史",
  settings: "设置",
};

let modalResolver = null;

async function api(path, opts = {}) {
  const res = await fetch(path, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (res.status === 401) {
    showLogin();
    throw new Error("unauthorized");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data.detail;
    const msg = typeof detail === "string" ? detail : res.statusText;
    throw new Error(msg || "request failed");
  }
  return data;
}

function toast(msg, type = "ok") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  $("#toast-root").appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

function showLogin() {
  $("#login-view").classList.remove("hidden");
  $("#app-view").classList.add("hidden");
}

function showApp() {
  $("#login-view").classList.add("hidden");
  $("#app-view").classList.remove("hidden");
}

function confirmModal(title, text, customTag = false) {
  $("#modal-title").textContent = title;
  $("#modal-text").textContent = text;
  $("#modal-tag-field").classList.toggle("hidden", !customTag);
  $("#modal-tag").value = "";
  $("#modal").classList.remove("hidden");
  if (customTag) $("#modal-tag").focus();
  return new Promise((resolve) => {
    modalResolver = resolve;
  });
}

function closeModal(ok) {
  $("#modal").classList.add("hidden");
  if (modalResolver) modalResolver(ok);
  modalResolver = null;
}

function badge(status) {
  const s = (status || "unknown").toLowerCase();
  const cls = [
    "running",
    "exited",
    "created",
    "update_available",
    "up_to_date",
    "success",
    "failed",
    "pull_failed",
    "skipped",
  ].includes(s)
    ? s
    : "unknown";
  return `<span class="badge badge-${cls}">${status || "unknown"}</span>`;
}

function shortId(id) {
  if (!id) return "—";
  const s = String(id).replace("sha256:", "");
  return s.slice(0, 12);
}

function fmtTime(ts) {
  if (!ts) return "—";
  try {
    return new Date(ts).toLocaleString();
  } catch {
    return ts;
  }
}

function switchPage(name) {
  $$(".page").forEach((p) => p.classList.add("hidden"));
  $(`#page-${name}`).classList.remove("hidden");
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.page === name));
  $("#page-title").textContent = titles[name] || name;
  if (name === "dashboard") loadDashboard();
  if (name === "containers") loadContainers();
  if (name === "history") loadHistory();
  if (name === "settings") loadSettings();
}

async function loadDashboard() {
  const d = await api("/api/dashboard");
  $("#stat-total").textContent = d.total;
  $("#stat-running").textContent = d.running;
  $("#stat-monitored").textContent = d.monitored;
  $("#stat-pending").textContent = d.pending_updates;
  $("#last-check").textContent = d.last_global_check
    ? `上次全局检查：${fmtTime(d.last_global_check)}`
    : "尚未全局检查";
  const box = $("#dash-history");
  if (!d.recent_history?.length) {
    box.innerHTML = `<div class="empty">暂无更新记录</div>`;
    return;
  }
  box.innerHTML = d.recent_history
    .map(
      (h) => `
    <div class="timeline-item">
      <span class="muted">${fmtTime(h.ts)}</span>
      <span><strong>${h.container}</strong> · ${h.image || ""}</span>
      ${badge(h.result)}
    </div>`
    )
    .join("");
}

async function loadContainers() {
  const data = await api("/api/containers");
  const body = $("#containers-body");
  const empty = $("#containers-empty");
  if (!data.items?.length) {
    body.innerHTML = "";
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");
  body.innerHTML = data.items
    .map((c) => {
      const monChecked = c.monitored && c.monitor_enabled ? "checked" : "";
      const monDisabled = c.is_self ? "disabled" : "";
      const strategy = c.tag_strategy === "newest" ? "newest" : "auto";
      const strategyDisabled = c.is_self ? "disabled" : "";
      return `<tr>
        <td><strong>${c.name}</strong>${c.is_self ? ' <span class="muted">(self)</span>' : ""}</td>
        <td class="muted">${c.image || "—"}</td>
        <td>${badge(c.status)}</td>
        <td>${badge(c.update_status)}</td>
        <td>
          <label class="switch">
            <input type="checkbox" data-monitor="${c.name}" ${monChecked} ${monDisabled} />
            <span></span>
          </label>
        </td>
        <td>
          <select class="strategy-select" data-strategy="${c.name}" ${strategyDisabled} title="仅对该容器生效">
            <option value="auto" ${strategy === "auto" ? "selected" : ""}>默认(semver)</option>
            <option value="newest" ${strategy === "newest" ? "selected" : ""}>按最新时间</option>
          </select>
        </td>
        <td class="actions">
          <button class="btn btn-ghost btn-xs" data-check="${c.name}" ${c.is_self ? "disabled" : ""}>检查</button>
          <button class="btn btn-primary btn-xs" data-update="${c.name}" ${c.is_self ? "disabled" : ""}>更新</button>
          <button class="btn btn-ghost btn-xs" data-update="${c.name}" data-custom-tag ${c.is_self ? "disabled" : ""}>指定版本</button>
        </td>
      </tr>`;
    })
    .join("");

  body.querySelectorAll("[data-monitor]").forEach((el) => {
    el.addEventListener("change", async () => {
      const name = el.dataset.monitor;
      try {
        if (el.checked) {
          await api("/api/monitors", {
            method: "POST",
            body: JSON.stringify({
            name,
            enabled: true,
            tag_strategy:
              document.querySelector(`[data-strategy="${name}"]`)?.value || "auto",
          }),
          });
          toast(`已监控 ${name}`);
        } else {
          await api(`/api/monitors/${encodeURIComponent(name)}`, { method: "DELETE" });
          toast(`已取消监控 ${name}`);
        }
      } catch (e) {
        toast(e.message, "err");
        el.checked = !el.checked;
      }
    });
  });

  
  body.querySelectorAll("[data-strategy]").forEach((el) => {
    el.addEventListener("change", async () => {
      const name = el.dataset.strategy;
      const tag_strategy = el.value === "newest" ? "newest" : "auto";
      try {
        const rowSwitch = document.querySelector(`[data-monitor="${name}"]`);
        if (!rowSwitch?.checked) {
          // 保存策略时自动开启监控，否则检查/定时任务用不到
          await api("/api/monitors", {
            method: "POST",
            body: JSON.stringify({ name, enabled: true, tag_strategy }),
          });
          if (rowSwitch) rowSwitch.checked = true;
          toast(`${name}: 已开启监控并设为${tag_strategy === "newest" ? "按最新时间" : "默认 semver"}`);
        } else {
          await api(`/api/monitors/${encodeURIComponent(name)}`, {
            method: "PATCH",
            body: JSON.stringify({ tag_strategy }),
          });
          toast(
            tag_strategy === "newest"
              ? `${name}: 已切换为按最新时间`
              : `${name}: 已切换为默认 semver`
          );
        }
        loadContainers();
      } catch (e) {
        toast(e.message, "err");
        loadContainers();
      }
    });
  });

body.querySelectorAll("[data-check]").forEach((el) => {
    el.addEventListener("click", async () => {
      const name = el.dataset.check;
      const tag_strategy =
        document.querySelector(`[data-strategy="${name}"]`)?.value || "auto";
      el.disabled = true;
      try {
        const r = await api("/api/check", {
          method: "POST",
          body: JSON.stringify({ name, auto_update: false, tag_strategy }),
        });
        const target = r.target_image ? ` → ${r.target_image}` : "";
        toast(
          r.status === "up_to_date"
            ? `${name}: 已是最新（${r.target_image || r.image || "同 tag"}）`
            : r.status === "update_available"
              ? `${name}: 发现更新${target}`
              : `${name}: ${r.status}${r.message ? " - " + r.message : ""}`,
          r.status === "failed" ? "err" : "ok"
        );
        loadContainers();
        loadDashboard();
      } catch (e) {
        toast(e.message, "err");
      } finally {
        el.disabled = false;
      }
    });
  });

body.querySelectorAll("[data-update]").forEach((el) => {
    el.addEventListener("click", async () => {
      const name = el.dataset.update;
      const tag_strategy =
        document.querySelector(`[data-strategy="${name}"]`)?.value || "auto";
      const customTag = el.hasAttribute("data-custom-tag");
      const ok = await confirmModal(
        customTag ? "指定版本" : "确认更新",
        customTag
          ? `从当前镜像仓库拉取指定标签并更新 ${name}。`
          : `将检查并更新容器 ${name}（策略: ${
              tag_strategy === "newest" ? "按最新时间" : "默认"
            }）。若有新镜像会重建容器。`,
        customTag
      );
      if (!ok) return;
      const requestBody = customTag
        ? { target_tag: $("#modal-tag").value }
        : { tag_strategy };
      el.disabled = true;
      try {
        const r = await api(`/api/update/${encodeURIComponent(name)}`, {
          method: "POST",
          body: JSON.stringify(requestBody),
        });
        toast(
          r.status === "up_to_date"
            ? `${name}: 已是最新（${r.target_image || r.image || "同 tag"}）`
            : r.status === "updated"
              ? `${name}: 更新成功${r.image ? " → " + r.image : ""}${
                  r.message ? " (" + r.message + ")" : ""
                }`
              : `${name}: ${r.status}${r.message ? " - " + r.message : ""}`,
          r.status === "failed" ? "err" : "ok"
        );
        loadContainers();
        loadDashboard();
        loadHistory();
      } catch (e) {
        toast(e.message, "err");
      } finally {
        el.disabled = false;
      }
    });
  });
}

async function loadHistory() {
  const data = await api("/api/history?limit=100");
  const body = $("#history-body");
  const empty = $("#history-empty");
  if (!data.items?.length) {
    body.innerHTML = "";
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");
  body.innerHTML = data.items
    .map(
      (h) => `<tr>
      <td class="muted">${fmtTime(h.ts)}</td>
      <td>${h.container}</td>
      <td class="muted">${h.image || "—"}</td>
      <td>${badge(h.result)}</td>
      <td class="muted">${h.message || `${shortId(h.old_id)} → ${shortId(h.new_id)}`}</td>
    </tr>`
    )
    .join("");
}

async function loadSettings() {
  const s = await api("/api/settings");
  $("#set-mode").value = s.schedule_mode || "interval";
  $("#set-hours").value = s.interval_hours || 6;
  $("#set-cron").value = s.cron || "0 3 * * *";
  $("#set-tg-enabled").checked = !!s.telegram_enabled;
  $("#set-tg-chat").value = s.telegram_chat_id || "";
  $("#set-tg-token").value = "";
  $("#tg-masked").textContent = s.telegram_bot_token_masked
    ? `当前 Token: ${s.telegram_bot_token_masked}`
    : "尚未配置 Token";
  $("#set-prune").checked = !!s.prune_dangling;
  $("#set-upgrade-tags").checked = s.upgrade_version_tags !== false;
  $("#set-pass").value = "";
}

async function saveSettings() {
  const body = {
    schedule_mode: $("#set-mode").value,
    interval_hours: Number($("#set-hours").value || 6),
    cron: $("#set-cron").value,
    telegram_enabled: $("#set-tg-enabled").checked,
    telegram_chat_id: $("#set-tg-chat").value,
    prune_dangling: $("#set-prune").checked,
    upgrade_version_tags: $("#set-upgrade-tags").checked,
  };
  const token = $("#set-tg-token").value.trim();
  if (token) body.telegram_bot_token = token;
  const pass = $("#set-pass").value;
  if (pass) body.new_password = pass;
  await api("/api/settings", { method: "PUT", body: JSON.stringify(body) });
  toast("设置已保存");
  loadSettings();
}

async function loadAppVersion() {
  try {
    const v = await fetch("/api/version").then((r) => r.json());
    const text = v.version ? `v${v.version}` : "v—";
    const side = $("#app-version");
    const login = $("#login-version");
    if (side) side.textContent = text;
    if (login) login.textContent = text;
    document.title = `Docker 自动更新 ${text}`;
  } catch {
    /* ignore */
  }
}

async function boot() {
  loadAppVersion();
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("#login-error").textContent = "";
    try {
      await api("/api/login", {
        method: "POST",
        body: JSON.stringify({
          username: $("#login-user").value,
          password: $("#login-pass").value,
        }),
      });
      await afterLogin();
    } catch (err) {
      $("#login-error").textContent = "用户名或密码错误";
    }
  });

  $("#btn-logout").addEventListener("click", async () => {
    await api("/api/logout", { method: "POST" });
    showLogin();
  });

  $$(".nav-item").forEach((b) =>
    b.addEventListener("click", () => switchPage(b.dataset.page))
  );
  $("#btn-check-all").addEventListener("click", async () => {
    const btn = $("#btn-check-all");
    btn.disabled = true;
    try {
      await api("/api/check", {
        method: "POST",
        body: JSON.stringify({ auto_update: true }),
      });
      toast("全局检查完成");
      loadDashboard();
      loadContainers();
    } catch (e) {
      toast(e.message, "err");
    } finally {
      btn.disabled = false;
    }
  });
  $("#btn-refresh-containers").addEventListener("click", () => loadContainers());
  $("#btn-save-settings").addEventListener("click", async () => {
    try {
      await saveSettings();
    } catch (e) {
      toast(e.message, "err");
    }
  });
  $("#modal-cancel").addEventListener("click", () => closeModal(false));
  $("#modal-ok").addEventListener("click", () => {
    if ($("#modal-tag-field").classList.contains("hidden") || $("#modal-tag").reportValidity()) {
      closeModal(true);
    }
  });

  try {
    const me = await api("/api/me");
    $("#whoami").textContent = me.username;
    showApp();
    switchPage("dashboard");
  } catch {
    showLogin();
  }
}

async function afterLogin() {
  const me = await api("/api/me");
  $("#whoami").textContent = me.username;
  await loadAppVersion();
  showApp();
  switchPage("dashboard");
  toast("登录成功");
}

boot();
