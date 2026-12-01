(() => {
  const state = {
    channel: "东财",
    asOfDate: "",
    mode: "threshold",
    query: "",
    items: [],
    sortKey: "fund_code",
    sortDir: "asc",
    today: "",
  };

  const els = {
    selectedDate: document.getElementById("selectedDate"),
    lastFetchedAt: document.getElementById("lastFetchedAt"),
    watchlistSource: document.getElementById("watchlistSource"),
    cardOpenOk: document.getElementById("cardOpenOk"),
    cardOpenLow: document.getElementById("cardOpenLow"),
    cardClosed: document.getElementById("cardClosed"),
    cardWatchArchive: document.getElementById("cardWatchArchive"),
    dateInput: document.getElementById("dateInput"),
    searchInput: document.getElementById("searchInput"),
    showAllToggle: document.getElementById("showAllToggle"),
    itemCount: document.getElementById("itemCount"),
    tableBody: document.getElementById("tableBody"),
    fetchEmBtn: document.getElementById("fetchEmBtn"),
    fetchStatus: document.getElementById("fetchStatus"),
    importFile: document.getElementById("importFile"),
    importBtn: document.getElementById("importBtn"),
    importStatus: document.getElementById("importStatus"),
    historyFrom: document.getElementById("historyFrom"),
    historyTo: document.getElementById("historyTo"),
    historyLoadBtn: document.getElementById("historyLoadBtn"),
    historyChannelHint: document.getElementById("historyChannelHint"),
    historyList: document.getElementById("historyList"),
    watchlistInput: document.getElementById("watchlistInput"),
    watchlistSaveBtn: document.getElementById("watchlistSaveBtn"),
    watchlistStatus: document.getElementById("watchlistStatus"),
    tabs: Array.from(document.querySelectorAll(".tab[data-channel]")),
    headers: Array.from(document.querySelectorAll("#limitTable th[data-key]")),
  };

  function formatDateTime(value) {
    if (!value) {
      return "—";
    }
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) {
      return String(value);
    }
    return d.toLocaleString("zh-CN", { hour12: false, timeZone: "Asia/Shanghai" });
  }

  function syncTabs() {
    els.tabs.forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.channel === state.channel);
    });
    els.historyChannelHint.textContent = `当前渠道：${state.channel}`;
  }

  function syncSortHeaders() {
    els.headers.forEach((th) => {
      th.classList.remove("sorted-asc", "sorted-desc");
      if (th.dataset.key === state.sortKey) {
        th.classList.add(state.sortDir === "asc" ? "sorted-asc" : "sorted-desc");
      }
    });
  }

  function sortedItems() {
    const rows = state.items.slice();
    const dir = state.sortDir === "asc" ? 1 : -1;
    const key = state.sortKey;
    rows.sort((a, b) => {
      const av = a[key];
      const bv = b[key];
      if (av === bv) {
        return 0;
      }
      if (av === null || av === undefined || av === "") {
        return 1;
      }
      if (bv === null || bv === undefined || bv === "") {
        return -1;
      }
      if (typeof av === "number" && typeof bv === "number") {
        return (av - bv) * dir;
      }
      return String(av).localeCompare(String(bv), "zh-CN") * dir;
    });
    return rows;
  }

  function renderTable() {
    const rows = sortedItems();
    const modeLabel = state.mode === "all" ? "完整日档" : "仅达标";
    els.itemCount.textContent = `${state.channel} · ${modeLabel} · ${rows.length} 只`;
    if (!rows.length) {
      els.tableBody.innerHTML =
        '<tr><td colspan="7" class="empty">当日该渠道无匹配数据。可抓取东财或导入安鑫乐，或切换日期/展开完整日档。</td></tr>';
      return;
    }
    els.tableBody.innerHTML = rows
      .map(
        (item) => `
      <tr>
        <td>${item.fund_code || "—"}</td>
        <td>${item.fund_name || "—"}</td>
        <td>${item.index_type || "—"}</td>
        <td>${item.status_raw || "—"}</td>
        <td>${item.limit_display || "—"}</td>
        <td>${item.source_channel || "—"}</td>
        <td>${formatDateTime(item.fetched_at)}</td>
      </tr>`
      )
      .join("");
  }

  function renderSummary(payload) {
    const summary = payload.summary || {};
    state.asOfDate = payload.as_of_date || state.asOfDate;
    els.selectedDate.textContent = state.asOfDate || "—";
    els.dateInput.value = state.asOfDate || "";
    els.lastFetchedAt.textContent = formatDateTime(summary.last_fetched_at);
    const source = payload.watchlist_source === "local_override" ? "本地覆盖" : "仓库默认";
    els.watchlistSource.textContent = source;
    els.cardOpenOk.textContent = String(summary.open_meets_threshold ?? 0);
    els.cardOpenLow.textContent = String(summary.open_below_threshold ?? 0);
    els.cardClosed.textContent = String(summary.paused_or_closed ?? 0);
    els.cardWatchArchive.textContent = `${summary.watchlist_size ?? 0} / ${summary.archived_rows ?? 0}`;
    state.items = Array.isArray(payload.items) ? payload.items : [];
    renderTable();
  }

  async function loadDay() {
    const params = new URLSearchParams({
      channel: state.channel,
      mode: state.mode,
      q: state.query,
    });
    if (state.asOfDate) {
      params.set("as_of_date", state.asOfDate);
    }
    try {
      const response = await fetch(`/api/day?${params.toString()}`);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const payload = await response.json();
      renderSummary(payload);
    } catch (err) {
      els.tableBody.innerHTML = `<tr><td colspan="7" class="empty">加载失败：${err.message}</td></tr>`;
    }
  }

  function defaultHistoryRange() {
    const end = state.today || state.asOfDate;
    if (!end) {
      return;
    }
    const endDate = new Date(`${end}T00:00:00+08:00`);
    const startDate = new Date(endDate);
    startDate.setDate(startDate.getDate() - 30);
    const toIso = (d) => d.toISOString().slice(0, 10);
    els.historyTo.value = end;
    els.historyFrom.value = toIso(startDate);
  }

  async function loadHistory() {
    const dateFrom = els.historyFrom.value;
    const dateTo = els.historyTo.value;
    if (!dateFrom || !dateTo) {
      els.historyList.innerHTML = '<p class="hint">请选择起止日期</p>';
      return;
    }
    const params = new URLSearchParams({
      date_from: dateFrom,
      date_to: dateTo,
      channel: state.channel,
    });
    try {
      const response = await fetch(`/api/history?${params.toString()}`);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const payload = await response.json();
      const days = Array.isArray(payload.days) ? payload.days : [];
      if (!days.length) {
        els.historyList.innerHTML = `<p class="hint">${state.channel} 在该区间无归档日</p>`;
        return;
      }
      els.historyList.innerHTML = days
        .map(
          (day) => `
        <button type="button" class="history-day" data-date="${day.as_of_date}">
          ${day.as_of_date}
          · 达标 <strong>${day.open_meets_threshold}</strong>
          / ${day.archived_rows}
        </button>`
        )
        .join("");
      Array.from(els.historyList.querySelectorAll(".history-day")).forEach((btn) => {
        btn.addEventListener("click", () => {
          state.asOfDate = btn.dataset.date;
          loadDay();
        });
      });
    } catch (err) {
      els.historyList.innerHTML = `<p class="hint">历史加载失败：${err.message}</p>`;
    }
  }

  async function loadWatchlist() {
    try {
      const response = await fetch("/api/watchlist");
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const payload = await response.json();
      const codes = Array.isArray(payload.codes) ? payload.codes : [];
      els.watchlistInput.value = codes.join("\n");
      const source = payload.source === "local_override" ? "本地覆盖" : "仓库默认";
      els.watchlistStatus.textContent = `${source} · ${codes.length} 只`;
    } catch (err) {
      els.watchlistStatus.textContent = `读取失败：${err.message}`;
    }
  }

  function parseCodes(raw) {
    return String(raw || "")
      .split(/[\s,;，；]+/)
      .map((x) => x.trim())
      .filter(Boolean);
  }

  async function saveWatchlist() {
    const codes = parseCodes(els.watchlistInput.value);
    els.watchlistSaveBtn.disabled = true;
    els.watchlistStatus.textContent = "保存中…";
    try {
      const response = await fetch("/api/watchlist", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ codes }),
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const payload = await response.json();
      const saved = Array.isArray(payload.codes) ? payload.codes : [];
      els.watchlistInput.value = saved.join("\n");
      els.watchlistStatus.textContent = `已写入本地覆盖 · ${saved.length} 只`;
      await loadDay();
    } catch (err) {
      els.watchlistStatus.textContent = `保存失败：${err.message}`;
    } finally {
      els.watchlistSaveBtn.disabled = false;
    }
  }

  async function fetchEm() {
    els.fetchEmBtn.disabled = true;
    els.fetchStatus.textContent = "抓取中（东财）…";
    try {
      const response = await fetch("/api/fetch-em", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ as_of_date: state.asOfDate || null }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || `HTTP ${response.status}`);
      }
      state.channel = "东财";
      state.asOfDate = payload.as_of_date || state.asOfDate;
      syncTabs();
      els.fetchStatus.textContent = `完成：${payload.as_of_date} 写入 ${payload.rows_written} 行（东财）。${payload.note || ""}`;
      await loadDay();
      await loadHistory();
    } catch (err) {
      els.fetchStatus.textContent = `失败：${err.message}`;
    } finally {
      els.fetchEmBtn.disabled = false;
    }
  }

  async function importAnxinle() {
    const file = els.importFile.files && els.importFile.files[0];
    if (!file) {
      els.importStatus.textContent = "请先选择 CSV 文件";
      return;
    }
    els.importBtn.disabled = true;
    els.importStatus.textContent = "导入中（安鑫乐）…";
    try {
      const body = new FormData();
      body.append("file", file);
      const response = await fetch("/api/import-anxinle?only_watchlist=true", {
        method: "POST",
        body,
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || `HTTP ${response.status}`);
      }
      state.channel = "安鑫乐";
      if (payload.date_max) {
        state.asOfDate = payload.date_max;
      }
      syncTabs();
      els.importStatus.textContent = `完成：写入 ${payload.rows_written} 行（安鑫乐），日期 ${payload.date_min || "—"} ~ ${payload.date_max || "—"}`;
      await loadDay();
      await loadHistory();
    } catch (err) {
      els.importStatus.textContent = `失败：${err.message}`;
    } finally {
      els.importBtn.disabled = false;
    }
  }

  async function boot() {
    try {
      const response = await fetch("/api/meta");
      if (response.ok) {
        const meta = await response.json();
        state.today = meta.today || "";
        state.asOfDate = meta.today || "";
      }
    } catch (_err) {
      // ignore; day API 仍可工作
    }
    syncTabs();
    syncSortHeaders();
    defaultHistoryRange();
    await Promise.all([loadDay(), loadWatchlist(), loadHistory()]);
  }

  els.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      state.channel = tab.dataset.channel;
      syncTabs();
      loadDay();
      loadHistory();
    });
  });

  els.dateInput.addEventListener("change", () => {
    state.asOfDate = els.dateInput.value;
    loadDay();
  });

  els.searchInput.addEventListener("input", () => {
    state.query = els.searchInput.value || "";
    loadDay();
  });

  els.showAllToggle.addEventListener("change", () => {
    state.mode = els.showAllToggle.checked ? "all" : "threshold";
    loadDay();
  });

  els.headers.forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.key;
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortKey = key;
        state.sortDir = "asc";
      }
      syncSortHeaders();
      renderTable();
    });
  });

  els.fetchEmBtn.addEventListener("click", fetchEm);
  els.importBtn.addEventListener("click", importAnxinle);
  els.historyLoadBtn.addEventListener("click", loadHistory);
  els.watchlistSaveBtn.addEventListener("click", saveWatchlist);

  boot();
})();
