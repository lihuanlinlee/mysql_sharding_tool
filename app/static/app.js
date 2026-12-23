/* MySQL 分库跨库检索工具 - 前端逻辑 */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const PAGE_SIZE = 20;

  const state = {
    config: {},
    dbList: [],
    jobId: null,
    pollTimer: null,
    lastSnapshot: null,
    // 结果分页
    page: 1,
    layout: [],
    totalRows: 0,
    columns: [],
  };

  // ---------- 通用请求 ----------
  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = text; }
    if (!res.ok) {
      const detail = data && data.detail ? data.detail : (data || res.statusText);
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  function setStatus(el, msg, type) {
    el.textContent = msg || "";
    el.className = "status" + (type ? " " + type : "");
  }

  // ---------- 配置 ----------
  function fillConfig(cfg) {
    state.config = cfg;
    $("cfg_host").value = cfg.host ?? "";
    $("cfg_port").value = cfg.port ?? 3306;
    $("cfg_user").value = cfg.user ?? "";
    $("cfg_password").value = cfg.password ?? "";
    $("cfg_charset").value = cfg.charset ?? "utf8mb4";
    $("cfg_db_regex").value = cfg.db_regex ?? "";
    $("cfg_connect_timeout").value = cfg.connect_timeout ?? 5;
    $("cfg_read_timeout").value = cfg.read_timeout ?? 30;
    $("cfg_concurrency").value = cfg.concurrency ?? 15;
    $("cfg_max_rows").value = cfg.max_rows ?? 500;
    $("q_concurrency").value = cfg.concurrency ?? 15;
    $("q_max_rows").value = cfg.max_rows ?? 500;
  }

  function readConfigForm() {
    return {
      host: $("cfg_host").value.trim(),
      port: Number($("cfg_port").value) || 3306,
      user: $("cfg_user").value.trim(),
      password: $("cfg_password").value,
      charset: $("cfg_charset").value.trim() || "utf8mb4",
      db_regex: $("cfg_db_regex").value.trim(),
      connect_timeout: Number($("cfg_connect_timeout").value) || 5,
      read_timeout: Number($("cfg_read_timeout").value) || 30,
      concurrency: Number($("cfg_concurrency").value) || 15,
      max_rows: Number($("cfg_max_rows").value) || 500,
    };
  }

  async function loadConfig() {
    try {
      const cfg = await api("/api/config");
      fillConfig(cfg);
    } catch (e) {
      setStatus($("connStatus"), "读取配置失败:" + e.message, "err");
    }
  }

  async function saveConfig() {
    try {
      const cfg = await api("/api/config", {
        method: "POST",
        body: JSON.stringify(readConfigForm()),
      });
      fillConfig(cfg);
      setStatus($("connStatus"), "配置已保存", "ok");
    } catch (e) {
      setStatus($("connStatus"), "保存失败:" + e.message, "err");
    }
  }

  async function testConnection() {
    setStatus($("connStatus"), "正在测试连接…", "warn");
    try {
      const r = await api("/api/config/test", {
        method: "POST",
        body: JSON.stringify(readConfigForm()),
      });
      setStatus($("connStatus"), r.message, r.ok ? "ok" : "err");
    } catch (e) {
      setStatus($("connStatus"), "测试失败:" + e.message, "err");
    }
  }

  // ---------- 分库发现 ----------
  function numOf(name) {
    const m = /[0-9]+$/.exec(name || "");
    return m ? Number(m[0]) : Number.MAX_SAFE_INTEGER;
  }

  function renderDbList() {
    const list = $("dbCheckList");
    list.innerHTML = "";
    state.dbList.forEach((db) => {
      const label = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = db;
      cb.checked = true;
      label.appendChild(cb);
      label.appendChild(document.createTextNode(db));
      list.appendChild(label);
    });
    $("dbCountTip").textContent = state.dbList.length
      ? `已发现 ${state.dbList.length} 个分库(${state.dbList[0]} … ${state.dbList[state.dbList.length - 1]})`
      : "尚未发现分库";
  }

  async function discover() {
    setStatus($("runStatus"), "正在自动发现分库…", "warn");
    try {
      const regex = $("cfg_db_regex").value.trim();
      const r = await api("/api/databases?regex=" + encodeURIComponent(regex));
      state.dbList = r.databases || [];
      renderDbList();
      setStatus($("runStatus"), `发现 ${r.count} 个分库`, "ok");
    } catch (e) {
      setStatus($("runStatus"), "发现失败:" + e.message, "err");
    }
  }

  // ---------- 范围选择 ----------
  function currentRangeMode() {
    const el = document.querySelector('input[name="rangeMode"]:checked');
    return el ? el.value : "all";
  }

  function computeSelected() {
    const mode = currentRangeMode();
    if (mode === "all") return state.dbList.slice();
    if (mode === "range") {
      const min = Number($("range_min").value) || 1;
      const max = Number($("range_max").value) || Infinity;
      return state.dbList.filter((d) => {
        const n = numOf(d);
        return n >= min && n <= max;
      });
    }
    // manual
    const checked = [];
    $("dbCheckList").querySelectorAll("input[type=checkbox]:checked").forEach((cb) => checked.push(cb.value));
    return checked;
  }

  function updateRangeUI() {
    const mode = currentRangeMode();
    $("rangeInputs").hidden = mode !== "range";
    $("manualBox").hidden = mode !== "manual";
  }

  // ---------- 执行查询 ----------
  async function startQuery() {
    const sql = $("sqlInput").value.trim();
    if (!sql) { alert("请输入查询 SQL"); return; }

    if (!state.dbList.length) { await discover(); }

    const selected = computeSelected();
    if (!selected.length) { alert("查询范围为空,请检查编号范围或手动勾选"); return; }

    const payload = {
      sql,
      databases: selected,
      concurrency: Number($("q_concurrency").value) || undefined,
      max_rows: Number($("q_max_rows").value) || undefined,
      customer_sql: $("customerSql").value.trim() || null,
    };

    $("btnRun").disabled = true;
    $("btnCancel").disabled = false;
    $("resultCard").hidden = true;
    $("progressWrap").hidden = false;
    $("progressFill").style.width = "0%";
    $("progressText").textContent = `0 / ${selected.length}`;
    setStatus($("runStatus"), "任务已提交,正在执行…", "warn");

    try {
      const r = await api("/api/query", { method: "POST", body: JSON.stringify(payload) });
      state.jobId = r.job_id;
      pollProgress();
    } catch (e) {
      $("btnRun").disabled = false;
      $("btnCancel").disabled = true;
      setStatus($("runStatus"), "提交失败:" + e.message, "err");
    }
  }

  function pollProgress() {
    clearTimeout(state.pollTimer);
    state.pollTimer = setTimeout(loadProgress, 600);
  }

  async function loadProgress() {
    if (!state.jobId) return;
    try {
      const snap = await api("/api/query/" + state.jobId);
      state.lastSnapshot = snap;

      const pct = snap.total ? Math.round((snap.completed / snap.total) * 100) : 0;
      $("progressFill").style.width = pct + "%";
      $("progressText").textContent = `${snap.completed} / ${snap.total}`;
      $("progressTime").textContent = `耗时 ${(snap.elapsed_ms / 1000).toFixed(1)}s`;

      const statusMap = { pending: "排队中…", running: "查询中…", done: "已完成", cancelled: "已取消", error: "出错" };
      const type = snap.status === "done" ? "ok" : snap.status === "error" ? "err" : "warn";
      setStatus($("runStatus"), statusMap[snap.status] || snap.status, type);

      if (snap.status === "pending" || snap.status === "running") {
        pollProgress();
      } else {
        $("btnRun").disabled = false;
        $("btnCancel").disabled = true;
        renderResults(snap);
      }
    } catch (e) {
      setStatus($("runStatus"), "获取进度失败:" + e.message, "err");
      $("btnRun").disabled = false;
      $("btnCancel").disabled = true;
    }
  }

  async function cancelQuery() {
    if (!state.jobId) return;
    try {
      await api(`/api/query/${state.jobId}/cancel`, { method: "POST" });
      setStatus($("runStatus"), "已请求取消,等待正在执行的查询返回…", "warn");
    } catch (e) {
      setStatus($("runStatus"), "取消失败:" + e.message, "err");
    }
  }

  // ---------- 结果渲染 ----------
  function renderResults(snap) {
    $("resultCard").hidden = false;
    const s = snap.summary || {};

    const chips = $("summaryChips");
    chips.innerHTML = "";
    const add = (text, cls) => {
      const c = document.createElement("span");
      c.className = "chip" + (cls ? " " + cls : "");
      c.innerHTML = text;
      chips.appendChild(c);
    };
    add(`分库总数 <b>${snap.total}</b>`);
    add(`成功 <b>${s.success || 0}</b>`, "ok");
    add(`有匹配 <b>${s.matched_databases || 0}</b>`, "ok");
    add(`命中记录 <b>${s.total_rows || 0}</b>`, "ok");
    if (s.failed) add(`异常 <b>${s.failed}</b>`, "err");
    add(`总耗时 <b>${(snap.elapsed_ms / 1000).toFixed(1)}s</b>`);

    renderTable(snap, true);
    renderFails(snap);
  }

  function renderTable(snap, resetPage) {
    const onlyMatched = $("onlyMatched").checked;
    let results = (snap.results || []).filter((r) => r.ok);
    if (onlyMatched) results = results.filter((r) => r.count > 0);

    // 合并列(以各结果列的去重并集为准)
    const columns = [];
    results.forEach((r) => (r.columns || []).forEach((c) => { if (!columns.includes(c)) columns.push(c); }));

    // 构建“行偏移”布局,便于 O(每页) 定位,避免一次性渲染海量行
    let total = 0;
    const layout = results.map((r) => {
      const start = total;
      total += (r.rows || []).length;
      return { r, start };
    });

    state.columns = columns;
    state.layout = layout;
    state.totalRows = total;
    if (resetPage) state.page = 1;

    const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
    state.page = Math.max(1, Math.min(state.page, pages));

    // 表头(序号 + 数据库 + 客户 + 业务字段)
    const head = $("resultHead");
    head.innerHTML = "";
    ["序号", "数据库", "客户"].concat(columns).forEach((name) => {
      const th = document.createElement("th");
      th.textContent = name;
      head.appendChild(th);
    });

    renderPageRows();
    renderPager();
  }

  function rowsForPage(page) {
    const from = (page - 1) * PAGE_SIZE;
    const to = from + PAGE_SIZE;
    const out = [];
    for (const item of state.layout) {
      const rows = item.r.rows || [];
      if (item.start >= to) break;                 // 已越过当前页
      if (item.start + rows.length <= from) continue; // 尚未到达当前页
      for (let i = 0; i < rows.length; i++) {
        const g = item.start + i;
        if (g >= from && g < to) out.push({ r: item.r, row: rows[i] });
      }
    }
    return out;
  }

  function renderPageRows() {
    const body = $("resultBody");
    body.innerHTML = "";
    const columns = state.columns;
    const startIndex = (state.page - 1) * PAGE_SIZE;
    const items = rowsForPage(state.page);

    items.forEach((item, idx) => {
      const tr = document.createElement("tr");

      const tdNo = document.createElement("td");
      tdNo.className = "rowno";
      tdNo.textContent = startIndex + idx + 1;
      tr.appendChild(tdNo);

      const tdDb = document.createElement("td");
      tdDb.className = "dbname";
      tdDb.textContent = item.r.database;
      tr.appendChild(tdDb);

      const tdCust = document.createElement("td");
      tdCust.textContent = item.r.customer || "";
      tr.appendChild(tdCust);

      const map = {};
      (item.r.columns || []).forEach((c, i) => { map[c] = item.row[i]; });
      columns.forEach((c) => {
        const td = document.createElement("td");
        td.textContent = map[c] === null || map[c] === undefined ? "" : map[c];
        tr.appendChild(td);
      });

      body.appendChild(tr);
    });

    if (!items.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.className = "empty";
      td.colSpan = columns.length + 3;
      td.textContent = "当前范围内无匹配记录。";
      tr.appendChild(td);
      body.appendChild(tr);
    }
  }

  function renderPager() {
    const pages = Math.max(1, Math.ceil(state.totalRows / PAGE_SIZE));
    $("pager").hidden = state.totalRows === 0;
    $("pageInfo").textContent = `共 ${state.totalRows} 条匹配记录`;
    $("pageNum").textContent = `${state.page} / ${pages}`;
    $("pageFirst").disabled = state.page <= 1;
    $("pagePrev").disabled = state.page <= 1;
    $("pageNext").disabled = state.page >= pages;
    $("pageLast").disabled = state.page >= pages;
    $("pageJump").value = state.page;
    $("pageJump").max = pages;

    $("tableTip").textContent = state.totalRows
      ? `当前展示第 ${(state.page - 1) * PAGE_SIZE + 1} ~ ${Math.min(state.page * PAGE_SIZE, state.totalRows)} 条(每页 ${PAGE_SIZE} 条)。`
      : "无匹配记录。";
  }

  function goPage(p) {
    const pages = Math.max(1, Math.ceil(state.totalRows / PAGE_SIZE));
    state.page = Math.max(1, Math.min(pages, Number(p) || 1));
    renderPageRows();
    renderPager();
  }

  function renderFails(snap) {
    const fails = (snap.results || []).filter((r) => !r.ok);
    $("failCount").textContent = fails.length;
    const ul = $("failList");
    ul.innerHTML = "";
    fails.forEach((r) => {
      const li = document.createElement("li");
      li.innerHTML = `<b>${r.database}</b> — ${escapeHtml(r.error || "未知错误")}`;
      ul.appendChild(li);
    });
    if (!fails.length) {
      const li = document.createElement("li");
      li.textContent = "无异常分库。";
      ul.appendChild(li);
    }
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function exportCsv() {
    if (!state.jobId) { alert("请先执行一次查询"); return; }
    window.open(`/api/query/${state.jobId}/export`, "_blank");
  }

  // ---------- 事件绑定 ----------
  function bind() {
    $("toggleConfig").addEventListener("click", () => {
      const body = $("configBody");
      const hidden = body.toggleAttribute("hidden");
      $("toggleConfig").textContent = hidden ? "展开" : "收起";
    });

    $("btnSaveConfig").addEventListener("click", saveConfig);
    $("btnTest").addEventListener("click", testConnection);
    $("btnRun").addEventListener("click", startQuery);
    $("btnCancel").addEventListener("click", cancelQuery);
    $("btnExport").addEventListener("click", exportCsv);

    document.querySelectorAll('input[name="rangeMode"]').forEach((el) => {
      el.addEventListener("change", async () => {
        updateRangeUI();
        if (currentRangeMode() !== "all" && !state.dbList.length) await discover();
      });
    });

    $("btnSelectAll").addEventListener("click", () => {
      $("dbCheckList").querySelectorAll("input[type=checkbox]").forEach((cb) => { cb.checked = true; });
    });
    $("btnClearAll").addEventListener("click", () => {
      $("dbCheckList").querySelectorAll("input[type=checkbox]").forEach((cb) => { cb.checked = false; });
    });

    $("onlyMatched").addEventListener("change", () => {
      if (state.lastSnapshot) renderTable(state.lastSnapshot, true);
    });

    // 分页控件
    $("pageFirst").addEventListener("click", () => goPage(1));
    $("pagePrev").addEventListener("click", () => goPage(state.page - 1));
    $("pageNext").addEventListener("click", () => goPage(state.page + 1));
    $("pageLast").addEventListener("click", () => goPage(Math.ceil(state.totalRows / PAGE_SIZE)));
    $("pageGo").addEventListener("click", () => goPage(Number($("pageJump").value)));
    $("pageJump").addEventListener("keydown", (e) => {
      if (e.key === "Enter") goPage(Number($("pageJump").value));
    });

    // 自动发现(首次进入)
    $("dbCountTip").addEventListener("click", discover);

    // Ctrl+Enter 快捷执行
    $("sqlInput").addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") startQuery();
    });
  }

  async function init() {
    bind();
    updateRangeUI();
    await loadConfig();
    try {
      const h = await api("/api/health");
      $("verBadge").textContent = "v" + (h.version || "?");
    } catch (e) { /* ignore */ }
    // 进入后自动尝试发现分库
    discover();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
