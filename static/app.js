(() => {
  const state = {
    channel: "东财",
    activeView: "limits",
    asOfDate: "",
    mode: "threshold",
    query: "",
    items: [],
    sortKey: "priority_rank",
    sortDir: "asc",
    today: "",
    archiveRanges: {
      东财: { date_min: null, date_max: null },
      安鑫乐: { date_min: null, date_max: null },
    },
    historyMode: "threshold",
    historyItems: [],
    historyDays: [],
    historySelectedDate: "",
    historyEmptyKind: null,
    searchTimer: null,
    quadrant: {
      loadedChannel: "",
      asOfDate: "",
      summary: null,
      items: [],
      indexGroups: [],
      metricsSource: "",
      metricsUpdatedAt: "",
      mode: "sharpe_3y",
      feeKey: "mgr_fee",
      indexFilter: "Nasdaq-100",
      statusFilter: "all",
      colorBy: "status",
      sortKey: "group_rank",
      sortDir: "asc",
      selectedMother: "",
    },
  };

  const els = {
    selectedDate: document.getElementById("selectedDate"),
    lastFetchedAt: document.getElementById("lastFetchedAt"),
    watchlistSource: document.getElementById("watchlistSource"),
    metricsSource: document.getElementById("metricsSource"),
    startupFetchHint: document.getElementById("startupFetchHint"),
    limitsView: document.getElementById("limitsView"),
    quadrantView: document.getElementById("quadrantView"),
    viewTabs: Array.from(document.querySelectorAll(".view-tab[data-view]")),
    cardOpenOk: document.getElementById("cardOpenOk"),
    cardThreshold: document.getElementById("cardThreshold"),
    cardOpenLow: document.getElementById("cardOpenLow"),
    cardClosed: document.getElementById("cardClosed"),
    cardWatchArchive: document.getElementById("cardWatchArchive"),
    coverageHint: document.getElementById("coverageHint"),
    dateInput: document.getElementById("dateInput"),
    searchInput: document.getElementById("searchInput"),
    showAllToggle: document.getElementById("showAllToggle"),
    itemCount: document.getElementById("itemCount"),
    dayLoading: document.getElementById("dayLoading"),
    dayTableHead: document.getElementById("dayTableHead"),
    tableBody: document.getElementById("tableBody"),
    fetchEmBtn: document.getElementById("fetchEmBtn"),
    fetchStatus: document.getElementById("fetchStatus"),
    importFile: document.getElementById("importFile"),
    importBtn: document.getElementById("importBtn"),
    importStatus: document.getElementById("importStatus"),
    refreshMetricsBtn: document.getElementById("refreshMetricsBtn"),
    refreshMetricsStatus: document.getElementById("refreshMetricsStatus"),
    historyFrom: document.getElementById("historyFrom"),
    historyTo: document.getElementById("historyTo"),
    historyLoadBtn: document.getElementById("historyLoadBtn"),
    historyExportBtn: document.getElementById("historyExportBtn"),
    historyChannelHint: document.getElementById("historyChannelHint"),
    historyLoading: document.getElementById("historyLoading"),
    historySummary: document.getElementById("historySummary"),
    historyTableHead: document.getElementById("historyTableHead"),
    historyTableBody: document.getElementById("historyTableBody"),
    historyShowAllToggle: document.getElementById("historyShowAllToggle"),
    historyDetailWrap: document.getElementById("historyDetailWrap"),
    watchlistInput: document.getElementById("watchlistInput"),
    watchlistPreview: document.getElementById("watchlistPreview"),
    watchlistSaveBtn: document.getElementById("watchlistSaveBtn"),
    watchlistStatus: document.getElementById("watchlistStatus"),
    tabs: Array.from(document.querySelectorAll(".tab[data-channel]")),
    rangeButtons: Array.from(document.querySelectorAll("[data-range]")),
    qCardBuyable: document.getElementById("qCardBuyable"),
    qCardChannelHint: document.getElementById("qCardChannelHint"),
    qCardLowFee: document.getElementById("qCardLowFee"),
    qCardPaused: document.getElementById("qCardPaused"),
    qCardMetricsMeta: document.getElementById("qCardMetricsMeta"),
    qCardMetricsSource: document.getElementById("qCardMetricsSource"),
    qModeSelect: document.getElementById("qModeSelect"),
    qFeeSelect: document.getElementById("qFeeSelect"),
    qIndexTabs: document.getElementById("qIndexTabs"),
    qStatusSelect: document.getElementById("qStatusSelect"),
    qColorSelect: document.getElementById("qColorSelect"),
    qAsOfDateLabel: document.getElementById("qAsOfDateLabel"),
    qChartTitle: document.getElementById("qChartTitle"),
    qChartSubtitle: document.getElementById("qChartSubtitle"),
    qLegend: document.getElementById("qLegend"),
    quadrantChartWrap: document.getElementById("quadrantChartWrap"),
    quadrantSvg: document.getElementById("quadrantSvg"),
    qTooltip: document.getElementById("qTooltip"),
    quadrantTableHead: document.getElementById("quadrantTableHead"),
    quadrantTableBody: document.getElementById("quadrantTableBody"),
  };

  const DESC_DEFAULT_KEYS = new Set([
    "limit_sort_amount",
    "best_limit_sort_amount",
    "sharpe_3y",
    "sharpe_1y",
    "scale_yi",
    "fund_age_years",
    "composite_score",
  ]);

  function formatShanghaiDate(date) {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(date);
    const lookup = Object.fromEntries(parts.map((part) => [part.type, part.value]));
    return `${lookup.year}-${lookup.month}-${lookup.day}`;
  }

  function addShanghaiDays(isoDate, deltaDays) {
    const base = new Date(`${isoDate}T12:00:00+08:00`);
    base.setUTCDate(base.getUTCDate() + deltaDays);
    return formatShanghaiDate(base);
  }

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

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function syncTabs() {
    els.tabs.forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.channel === state.channel);
    });
    els.historyChannelHint.textContent = `当前渠道：${state.channel}`;
    rebuildDayTableHead();
    rebuildHistoryTableHead();
  }

  function syncViewTabs() {
    els.viewTabs.forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.view === state.activeView);
    });
    const isQuadrant = state.activeView === "quadrant";
    if (els.limitsView) {
      els.limitsView.hidden = isQuadrant;
    }
    if (els.quadrantView) {
      els.quadrantView.hidden = !isQuadrant;
    }
  }

  function isAnxinle() {
    return state.channel === "安鑫乐";
  }

  function rebuildDayTableHead() {
    const axl = isAnxinle();
    els.dayTableHead.innerHTML = `
      <tr>
        <th data-key="fund_code">代码</th>
        <th data-key="fund_name">名称</th>
        <th data-key="index_type">指数类型</th>
        <th data-key="status_raw">申购状态</th>
        <th data-key="limit_sort_amount">日累计限额</th>
        ${axl ? '<th data-key="agency_limit">代销限额</th><th data-key="direct_limit">直销限额</th>' : ""}
        <th data-key="mgr_fee">管理费</th>
        <th data-key="total_fee">综合费</th>
        <th data-key="sharpe_3y">3年夏普</th>
        <th data-key="track_error">跟踪误差</th>
        <th data-key="fetched_at">抓取时间</th>
      </tr>`;
    bindDaySortHeaders();
    syncSortHeaders();
  }

  function rebuildHistoryTableHead() {
    const axl = isAnxinle();
    els.historyTableHead.innerHTML = `
      <tr>
        <th>日期</th>
        <th>代码</th>
        <th>名称</th>
        <th>指数类型</th>
        <th>申购状态</th>
        <th>日累计限额</th>
        ${axl ? "<th>代销限额</th><th>直销限额</th>" : ""}
        <th>管理费</th>
        <th>3年夏普</th>
        <th>跟踪误差</th>
        <th>抓取时间</th>
      </tr>`;
  }

  function bindDaySortHeaders() {
    Array.from(els.dayTableHead.querySelectorAll("th[data-key]")).forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.key;
        if (state.sortKey === key) {
          state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        } else {
          state.sortKey = key;
          state.sortDir = DESC_DEFAULT_KEYS.has(key) ? "desc" : "asc";
        }
        syncSortHeaders();
        renderTable();
      });
    });
  }

  function syncSortHeaders() {
    Array.from(els.dayTableHead.querySelectorAll("th[data-key]")).forEach((th) => {
      th.classList.remove("sorted-asc", "sorted-desc");
      if (th.dataset.key === state.sortKey) {
        th.classList.add(state.sortDir === "asc" ? "sorted-asc" : "sorted-desc");
      }
    });
  }

  function sortListBy(items, sortKey, sortDir, tieBreaker) {
    const rows = items.slice();
    const dir = sortDir === "asc" ? 1 : -1;
    rows.sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      const aEmpty = av === null || av === undefined || av === "";
      const bEmpty = bv === null || bv === undefined || bv === "";
      if (aEmpty && bEmpty) {
        return tieBreaker(a, b);
      }
      if (aEmpty) {
        return 1;
      }
      if (bEmpty) {
        return -1;
      }
      if (av === bv) {
        return tieBreaker(a, b);
      }
      if (typeof av === "number" && typeof bv === "number") {
        return (av - bv) * dir;
      }
      return String(av).localeCompare(String(bv), "zh-CN") * dir;
    });
    return rows;
  }

  function sortedItems() {
    return sortListBy(
      state.items,
      state.sortKey,
      state.sortDir,
      (a, b) => (a.priority_rank || 0) - (b.priority_rank || 0)
    );
  }

  function rowClass(item) {
    if (item.agency_paused || item.row_kind === "paused") {
      return "row-paused";
    }
    if (item.row_kind === "qualifying" || item.meets_threshold_50) {
      return "row-ok";
    }
    return "row-warn";
  }

  function statusLabel(item) {
    return item.status_display || item.status_raw || "—";
  }

  function dayColspan() {
    return isAnxinle() ? 12 : 10;
  }

  function historyColspan() {
    return isAnxinle() ? 12 : 10;
  }

  function feeBreakdownTitle(item) {
    const parts = [
      `管理费 ${item.mgr_fee_display || "—"}`,
      `托管费 ${item.trust_fee_display || "—"}`,
      `销售服务费 ${item.sales_fee_display || "—"}`,
    ];
    return parts.join(" + ");
  }

  function renderTable() {
    const rows = sortedItems();
    const modeLabel = state.mode === "all" ? "完整日档" : "仅达标";
    els.itemCount.textContent = `${state.channel} · ${modeLabel} · ${rows.length} 只`;
    if (!rows.length) {
      els.tableBody.innerHTML = `<tr><td colspan="${dayColspan()}" class="empty">当日该渠道无匹配数据。可在「维护」中抓取东财或导入安鑫乐，或切换日期/展开完整日档。</td></tr>`;
      return;
    }
    const axl = isAnxinle();
    els.tableBody.innerHTML = rows
      .map((item) => {
        const agencyPausedMark = item.agency_paused
          ? '<span class="tag-paused">代销暂停</span>'
          : "";
        return `
      <tr class="${rowClass(item)}">
        <td>${escapeHtml(item.fund_code || "—")}</td>
        <td>${escapeHtml(item.fund_name || "—")}</td>
        <td>${escapeHtml(item.index_type || "—")}</td>
        <td>${escapeHtml(statusLabel(item))} ${agencyPausedMark}</td>
        <td>${escapeHtml(item.limit_display || "—")}</td>
        ${
          axl
            ? `<td>${escapeHtml(item.agency_limit_display || "—")}</td><td>${escapeHtml(
                item.direct_limit_display || "—"
              )}</td>`
            : ""
        }
        <td>${escapeHtml(item.mgr_fee_display || "—")}</td>
        <td title="${escapeHtml(feeBreakdownTitle(item))}">${escapeHtml(item.total_fee_display || "—")}</td>
        <td>${escapeHtml(item.sharpe_3y_display || "—")}</td>
        <td>${escapeHtml(item.track_error_display || "—")}</td>
        <td>${escapeHtml(formatDateTime(item.fetched_at))}</td>
      </tr>`;
      })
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
    if (summary.coverage_hint) {
      els.coverageHint.hidden = false;
      els.coverageHint.textContent = summary.coverage_hint;
    } else {
      els.coverageHint.hidden = true;
      els.coverageHint.textContent = "";
    }
    if (payload.archive_range) {
      state.archiveRanges[state.channel] = payload.archive_range;
    }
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
    els.dayLoading.hidden = false;
    try {
      const response = await fetch(`/api/day?${params.toString()}`);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const payload = await response.json();
      renderSummary(payload);
    } catch (err) {
      els.tableBody.innerHTML = `<tr><td colspan="${dayColspan()}" class="empty">加载失败：${escapeHtml(
        err.message
      )}</td></tr>`;
    } finally {
      els.dayLoading.hidden = true;
    }
  }

  function currentArchiveRange() {
    return state.archiveRanges[state.channel] || { date_min: null, date_max: null };
  }

  function applyHistoryRange(kind) {
    const range = currentArchiveRange();
    const end = range.date_max || state.today || state.asOfDate;
    if (!end) {
      return;
    }
    if (kind === "all") {
      els.historyFrom.value = range.date_min || end;
      els.historyTo.value = range.date_max || end;
      return;
    }
    const days = kind === "90" ? 90 : 30;
    const startCandidate = addShanghaiDays(end, -days);
    const min = range.date_min;
    els.historyTo.value = end;
    els.historyFrom.value = min && startCandidate < min ? min : startCandidate;
  }

  function defaultHistoryRange() {
    const range = currentArchiveRange();
    if (range.date_min && range.date_max) {
      els.historyFrom.value = range.date_min;
      els.historyTo.value = range.date_max;
      return;
    }
    const end = state.today || state.asOfDate;
    if (!end) {
      return;
    }
    els.historyTo.value = end;
    els.historyFrom.value = addShanghaiDays(end, -30);
  }

  function visibleHistoryItems() {
    if (!state.historySelectedDate) {
      return state.historyItems;
    }
    return state.historyItems.filter((item) => item.as_of_date === state.historySelectedDate);
  }

  function renderHistorySummary() {
    const days = state.historyDays;
    if (!days.length) {
      els.historySummary.innerHTML = "";
      return;
    }
    els.historySummary.innerHTML = days
      .map((day) => {
        const selected =
          day.as_of_date === state.historySelectedDate ? "history-day selected" : "history-day";
        const hint = day.coverage_hint
          ? `<span class="day-hint">${escapeHtml(day.coverage_hint)}</span>`
          : "";
        return `
        <button type="button" class="${selected}" data-date="${escapeHtml(day.as_of_date)}">
          <span class="day-date">${escapeHtml(day.as_of_date)}</span>
          <span class="day-meta">达标 ${day.open_meets_threshold} / 归档 ${day.archived_rows}</span>
          ${hint}
        </button>`;
      })
      .join("");
    Array.from(els.historySummary.querySelectorAll(".history-day")).forEach((btn) => {
      btn.addEventListener("click", () => {
        const date = btn.dataset.date;
        state.historySelectedDate =
          state.historySelectedDate === date ? "" : date;
        renderHistorySummary();
        renderHistoryTable();
        if (state.historySelectedDate) {
          els.historyDetailWrap.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });
    });
  }

  function renderHistoryTable() {
    const rows = visibleHistoryItems();
    const axl = isAnxinle();
    if (!state.historyDays.length) {
      const message =
        state.historyEmptyKind === "no_archive"
          ? `${state.channel} 在该区间无归档`
          : "请选择起止日期后查询";
      els.historyTableBody.innerHTML = `<tr><td colspan="${historyColspan()}" class="empty">${escapeHtml(
        message
      )}</td></tr>`;
      return;
    }
    if (!rows.length) {
      const message =
        state.historyEmptyKind === "no_qualifying" || state.historyMode === "threshold"
          ? state.historySelectedDate
            ? `${state.historySelectedDate} 有归档但无达标行（可展开全部历史行）`
            : "该区间有归档但无达标行（可展开全部历史行）"
          : "无匹配历史行";
      els.historyTableBody.innerHTML = `<tr><td colspan="${historyColspan()}" class="empty">${escapeHtml(
        message
      )}</td></tr>`;
      return;
    }
    els.historyTableBody.innerHTML = rows
      .map((item) => {
        const selectedClass =
          item.as_of_date === state.historySelectedDate ? "row-selected" : "";
        const agencyPausedMark = item.agency_paused
          ? '<span class="tag-paused">代销暂停</span>'
          : "";
        return `
      <tr class="${rowClass(item)} ${selectedClass}" data-date="${escapeHtml(item.as_of_date)}">
        <td>${escapeHtml(item.as_of_date || "—")}</td>
        <td>${escapeHtml(item.fund_code || "—")}</td>
        <td>${escapeHtml(item.fund_name || "—")}</td>
        <td>${escapeHtml(item.index_type || "—")}</td>
        <td>${escapeHtml(statusLabel(item))} ${agencyPausedMark}</td>
        <td>${escapeHtml(item.limit_display || "—")}</td>
        ${
          axl
            ? `<td>${escapeHtml(item.agency_limit_display || "—")}</td><td>${escapeHtml(
                item.direct_limit_display || "—"
              )}</td>`
            : ""
        }
        <td>${escapeHtml(item.mgr_fee_display || "—")}</td>
        <td>${escapeHtml(item.sharpe_3y_display || "—")}</td>
        <td>${escapeHtml(item.track_error_display || "—")}</td>
        <td>${escapeHtml(formatDateTime(item.fetched_at))}</td>
      </tr>`;
      })
      .join("");
  }

  async function loadHistory() {
    const dateFrom = els.historyFrom.value;
    const dateTo = els.historyTo.value;
    if (!dateFrom || !dateTo) {
      els.historySummary.innerHTML = "";
      els.historyTableBody.innerHTML = `<tr><td colspan="${historyColspan()}" class="empty">请选择起止日期</td></tr>`;
      return;
    }
    const params = new URLSearchParams({
      date_from: dateFrom,
      date_to: dateTo,
      channel: state.channel,
      mode: state.historyMode,
    });
    els.historyLoading.hidden = false;
    try {
      const response = await fetch(`/api/history?${params.toString()}`);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const payload = await response.json();
      state.historyDays = Array.isArray(payload.days) ? payload.days : [];
      state.historyItems = Array.isArray(payload.items) ? payload.items : [];
      state.historyEmptyKind = payload.empty_kind || null;
      if (payload.archive_range) {
        state.archiveRanges[state.channel] = payload.archive_range;
      }
      if (
        state.historySelectedDate &&
        !state.historyDays.some((day) => day.as_of_date === state.historySelectedDate)
      ) {
        state.historySelectedDate = "";
      }
      renderHistorySummary();
      renderHistoryTable();
    } catch (err) {
      els.historySummary.innerHTML = "";
      els.historyTableBody.innerHTML = `<tr><td colspan="${historyColspan()}" class="empty">历史加载失败：${escapeHtml(
        err.message
      )}</td></tr>`;
    } finally {
      els.historyLoading.hidden = true;
    }
  }

  function exportHistoryCsv() {
    const rows = visibleHistoryItems();
    if (!rows.length) {
      return;
    }
    const axl = isAnxinle();
    const headers = axl
      ? ["日期", "代码", "名称", "指数类型", "申购状态", "日累计限额", "代销限额", "直销限额", "管理费", "3年夏普", "跟踪误差", "抓取时间"]
      : ["日期", "代码", "名称", "指数类型", "申购状态", "日累计限额", "管理费", "3年夏普", "跟踪误差", "抓取时间"];
    const lines = [headers.join(",")];
    rows.forEach((item) => {
      const cols = [
        item.as_of_date,
        item.fund_code,
        item.fund_name,
        item.index_type,
        statusLabel(item),
        item.limit_display,
      ];
      if (axl) {
        cols.push(item.agency_limit_display || "", item.direct_limit_display || "");
      }
      cols.push(
        item.mgr_fee_display || "—",
        item.sharpe_3y_display || "—",
        item.track_error_display || "—",
        item.fetched_at || ""
      );
      lines.push(
        cols
          .map((value) => `"${String(value ?? "").replace(/"/g, '""')}"`)
          .join(",")
      );
    });
    const blob = new Blob(["\uFEFF" + lines.join("\n")], {
      type: "text/csv;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `qdii-limit-history-${state.channel}-${els.historyFrom.value}-${els.historyTo.value}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  // ==================== 四象限选基视图 ====================

  function filteredQuadrantItems() {
    const q = state.quadrant;
    return q.items.filter((item) => {
      if (q.indexFilter && item.index_type !== q.indexFilter) {
        return false;
      }
      if (q.statusFilter === "qualifying" && item.best_row_kind !== "qualifying") {
        return false;
      }
      if (
        q.statusFilter === "paused_or_low" &&
        item.best_row_kind !== "paused" &&
        item.best_row_kind !== "insufficient"
      ) {
        return false;
      }
      return true;
    });
  }

  function renderIndexGroupTabs() {
    if (!els.qIndexTabs) {
      return;
    }
    const q = state.quadrant;
    const groups = Array.isArray(q.indexGroups) && q.indexGroups.length
      ? q.indexGroups
      : [
          { index_type: "Nasdaq-100", label: "纳斯达克100", count: 0 },
          { index_type: "S&P 500", label: "标普500", count: 0 },
          { index_type: "S&P 500 equal-weight", label: "标普500等权", count: 0 },
        ];
    if (!groups.some((g) => g.index_type === q.indexFilter) && groups.length) {
      q.indexFilter = groups[0].index_type;
    }
    els.qIndexTabs.innerHTML = groups
      .map((group) => {
        const active = group.index_type === q.indexFilter ? "active" : "";
        return `<button type="button" class="tab q-index-tab ${active}" role="tab" aria-selected="${
          active ? "true" : "false"
        }" data-index-type="${escapeHtml(group.index_type)}">${escapeHtml(
          group.label || group.index_type
        )}（${Number(group.count) || 0}）</button>`;
      })
      .join("");
    Array.from(els.qIndexTabs.querySelectorAll(".q-index-tab")).forEach((btn) => {
      btn.addEventListener("click", () => {
        state.quadrant.indexFilter = btn.dataset.indexType;
        state.quadrant.selectedMother = "";
        state.quadrant.sortKey = "group_rank";
        state.quadrant.sortDir = "asc";
        renderQuadrantAll();
      });
    });
  }

  function quadrantRowClass(item) {
    if (item.best_row_kind === "qualifying") {
      return "row-ok";
    }
    if (item.best_row_kind === "insufficient") {
      return "row-warn";
    }
    return "row-paused";
  }

  function bubbleColor(item) {
    if (state.quadrant.colorBy === "index") {
      if (item.index_type === "S&P 500") {
        return "#d4a017";
      }
      if (item.index_type === "S&P 500 equal-weight") {
        return "#e35d6a";
      }
      return "#2f9e78";
    }
    if (item.best_row_kind === "qualifying") {
      return "#2f9e78";
    }
    if (item.best_row_kind === "insufficient") {
      return "#d4a017";
    }
    return "#708a7e";
  }

  function renderQuadrantLegend() {
    const colorBy = state.quadrant.colorBy;
    const entries =
      colorBy === "index"
        ? [
            { label: "标普500", color: "#d4a017" },
            { label: "纳斯达克100", color: "#2f9e78" },
            { label: "标普500等权", color: "#e35d6a" },
          ]
        : [
            { label: "今日可买 (达标)", color: "#2f9e78" },
            { label: "开放不足阈值", color: "#d4a017" },
            { label: "暂停 / 未归档", color: "#708a7e" },
          ];
    els.qLegend.innerHTML = entries
      .map(
        (entry) =>
          `<span class="q-legend-item"><span class="q-legend-dot" style="background:${entry.color}"></span>${escapeHtml(
            entry.label
          )}</span>`
      )
      .join("");
  }

  function renderQuadrantHeaderAndCards() {
    const q = state.quadrant;
    const s = q.summary || {};
    els.qCardBuyable.textContent = String(s.buyable_mothers ?? 0);
    els.qCardLowFee.textContent = String(s.low_fee_buyable ?? 0);
    els.qCardPaused.textContent = String(
      (s.below_threshold_mothers ?? 0) + (s.paused_mothers ?? 0)
    );
    els.qCardChannelHint.textContent = `${state.channel} · 业务日 ${q.asOfDate || "—"}`;
    const metaLabel = q.metricsUpdatedAt ? formatDateTime(q.metricsUpdatedAt) : "—";
    els.qCardMetricsMeta.textContent = metaLabel;
    els.qCardMetricsSource.textContent =
      q.metricsSource === "local_override" ? "本地实时覆盖 (fund_metrics.json)" : "内置基线快照";
    els.qAsOfDateLabel.textContent = `联动渠道：${state.channel}（${q.asOfDate || "无归档"}）`;

    const feeLabel = q.feeKey === "base_total_fee" ? "综合费(管+托)" : "管理费率";
    const yLabelMap = {
      sharpe_3y: "近3年夏普比率",
      sharpe_1y: "近1年夏普比率",
      track_error: "跟踪误差(%)",
      track_diff: "跟踪偏离(%)",
    };
    const subHintMap = {
      sharpe_3y: "仅当前指数组内比较；左上为「低费 + 高夏普」黄金区；气泡大小代表基金规模",
      sharpe_1y: "仅当前指数组内比较；左上为「低费 + 高近1年夏普」区；气泡大小代表基金规模",
      track_error: "仅当前指数组内比较；左下为「低费 + 低误差」黄金区；气泡大小代表基金规模",
      track_diff: "仅当前指数组内比较；跟踪偏离取官方字段，无值不绘制；近原点更贴指数",
    };
    els.qChartTitle.textContent = `四象限散点：${feeLabel} vs ${yLabelMap[q.mode] || q.mode}`;
    els.qChartSubtitle.textContent = subHintMap[q.mode] || "";
  }

  function showTooltip(event, item) {
    const sharesHtml = (item.shares || [])
      .map((s) => {
        const cls =
          s.row_kind === "qualifying"
            ? "ok"
            : s.row_kind === "insufficient"
            ? "warn"
            : "";
        const chipLimit = s.row_kind === "paused" ? "暂停" : s.limit_display;
        return `<span class="q-share-chip ${cls}">${escapeHtml(s.fund_code)}：${escapeHtml(
          chipLimit
        )}</span>`;
      })
      .join("");
    const bestLine =
      item.best_row_kind === "paused"
        ? "今日状态：<strong>暂停申购</strong>"
        : `今日最优：<strong>${escapeHtml(item.best_code)}（${escapeHtml(
            item.best_limit_display
          )}）</strong>`;
    els.qTooltip.innerHTML = `
      <div class="q-tooltip-title">${escapeHtml(item.mother_code)} · ${escapeHtml(item.fund_name)}</div>
      <div>指数：${escapeHtml(item.index_type)} ｜ 规模：${escapeHtml(item.scale_display)}</div>
      <div>管理费：${escapeHtml(item.mgr_fee_display)} ｜ 管+托：${escapeHtml(
      item.base_total_fee_display
    )}</div>
      <div>3年夏普：${escapeHtml(item.sharpe_3y_display)} ｜ 1年夏普：${escapeHtml(
      item.sharpe_1y_display
    )} ｜ 跟踪误差：${escapeHtml(item.track_error_display)}</div>
      <div>跟踪偏离：${escapeHtml(
      item.track_diff_display || "—"
    )}${
      item.track_diff_label ? `（${escapeHtml(item.track_diff_label)}）` : "（无官方值）"
    } ｜ 成立年限：${escapeHtml(item.fund_age_display || "—")}</div>
      <div>组内综合分排名：${
        item.group_rank !== null && item.group_rank !== undefined
          ? escapeHtml(String(item.group_rank))
          : "—"
      }</div>
      <div>${bestLine}</div>
      <div class="q-share-chips">${sharesHtml}</div>
    `;
    els.qTooltip.hidden = false;
    const rect = els.quadrantChartWrap.getBoundingClientRect();
    const relX = event.clientX - rect.left;
    const relY = event.clientY - rect.top;
    const tipWidth = els.qTooltip.offsetWidth || 260;
    const tipHeight = els.qTooltip.offsetHeight || 150;
    const left = Math.min(Math.max(8, relX + 14), Math.max(8, rect.width - tipWidth - 10));
    const top = Math.min(Math.max(8, relY - 12), Math.max(8, rect.height - tipHeight - 10));
    els.qTooltip.style.left = `${left}px`;
    els.qTooltip.style.top = `${top}px`;
  }

  function hideTooltip() {
    if (els.qTooltip) {
      els.qTooltip.hidden = true;
    }
  }

  function renderQuadrantChart(items) {
    const svg = els.quadrantSvg;
    if (!svg) {
      return;
    }
    const q = state.quadrant;
    const xKey = q.feeKey;
    const yKey = q.mode;
    const points = items.filter(
      (item) => typeof item[xKey] === "number" && typeof item[yKey] === "number"
    );

    const W = 920;
    const H = 440;
    const M = { left: 68, right: 32, top: 30, bottom: 52 };
    const plotW = W - M.left - M.right;
    const plotH = H - M.top - M.bottom;

    if (!points.length) {
      const emptyHint =
        yKey === "track_diff"
          ? "当前指数组暂无官方跟踪偏离数值（不推算）；可切换跟踪误差或其他视角"
          : "当前筛选条件下暂无可绘制的指标点（如部分新基金暂无 3 年夏普，可切换至「近1年夏普」或「跟踪误差」）";
      svg.innerHTML = `<text x="${W / 2}" y="${H / 2}" text-anchor="middle" fill="#9bb5a8" font-size="14">${emptyHint}</text>`;
      return;
    }

    const xs = points.map((p) => p[xKey]);
    const ys = points.map((p) => p[yKey]);
    let xMin = Math.min(...xs);
    let xMax = Math.max(...xs);
    let yMin = Math.min(...ys);
    let yMax = Math.max(...ys);

    const xPad = Math.max(0.08, (xMax - xMin) * 0.15);
    const yPad = Math.max(0.12, (yMax - yMin) * 0.16);
    xMin = Math.max(0, Math.floor((xMin - xPad) * 20) / 20);
    xMax = Math.ceil((xMax + xPad) * 20) / 20;
    const isAbsTrackMetric = yKey === "track_error" || yKey === "track_diff";
    if (yKey === "track_error") {
      yMin = Math.max(0, yMin - yPad);
    } else if (yKey === "track_diff") {
      yMin = yMin - yPad;
    } else {
      yMin = yMin - yPad;
    }
    yMax = yMax + yPad;
    if (xMax <= xMin) {
      xMax = xMin + 0.5;
    }
    if (yMax <= yMin) {
      yMax = yMin + 0.5;
    }

    const toX = (val) => M.left + ((val - xMin) / (xMax - xMin)) * plotW;
    const toY = (val) => M.top + (1 - (val - yMin) / (yMax - yMin)) * plotH;

    const xRef = xKey === "base_total_fee" ? 0.80 : 0.60;
    const yRef =
      yKey === "sharpe_3y" ? 0.60 : yKey === "sharpe_1y" ? 0.0 : yKey === "track_diff" ? 0.0 : 1.50;

    const parts = [];

    // Golden zone highlight
    const refXClamped = Math.min(Math.max(toX(xRef), M.left), W - M.right);
    const refYClamped = Math.min(Math.max(toY(yRef), M.top), H - M.bottom);
    if (isAbsTrackMetric) {
      // For track_error (non-negative): bottom-left. For track_diff (signed): band around 0.
      if (yKey === "track_error") {
        parts.push(
          `<rect x="${M.left}" y="${refYClamped}" width="${Math.max(
            0,
            refXClamped - M.left
          )}" height="${Math.max(0, H - M.bottom - refYClamped)}" fill="rgba(47, 158, 120, 0.09)" />`
        );
        parts.push(
          `<text x="${M.left + 10}" y="${H - M.bottom - 10}" fill="#6fe3b8" font-size="11">黄金区：低费 + 低误差</text>`
        );
      } else {
        const zeroY = toY(0);
        const halfBand = Math.max(18, Math.abs(toY(0.5) - zeroY));
        const y1 = Math.max(M.top, zeroY - halfBand);
        const y2 = Math.min(H - M.bottom, zeroY + halfBand);
        parts.push(
          `<rect x="${M.left}" y="${y1}" width="${Math.max(
            0,
            refXClamped - M.left
          )}" height="${Math.max(0, y2 - y1)}" fill="rgba(47, 158, 120, 0.09)" />`
        );
        parts.push(
          `<text x="${M.left + 10}" y="${Math.min(y2 - 8, H - M.bottom - 10)}" fill="#6fe3b8" font-size="11">参考区：低费 + 偏离近 0</text>`
        );
      }
    } else {
      // Top-left is golden (low fee + high sharpe)
      parts.push(
        `<rect x="${M.left}" y="${M.top}" width="${Math.max(
          0,
          refXClamped - M.left
        )}" height="${Math.max(0, refYClamped - M.top)}" fill="rgba(47, 158, 120, 0.09)" />`
      );
      parts.push(
        `<text x="${M.left + 10}" y="${M.top + 18}" fill="#6fe3b8" font-size="11">黄金区：低费 + 高夏普</text>`
      );
    }

    // Grid lines (5 steps)
    for (let i = 0; i <= 4; i += 1) {
      const xv = xMin + ((xMax - xMin) * i) / 4;
      const px = toX(xv);
      parts.push(
        `<line x1="${px}" y1="${M.top}" x2="${px}" y2="${H - M.bottom}" stroke="rgba(232,242,236,0.08)" stroke-width="1" />`
      );
      parts.push(
        `<text x="${px}" y="${H - M.bottom + 18}" text-anchor="middle" fill="#9bb5a8" font-size="11">${xv.toFixed(
          2
        )}%</text>`
      );

      const yv = yMin + ((yMax - yMin) * i) / 4;
      const py = toY(yv);
      parts.push(
        `<line x1="${M.left}" y1="${py}" x2="${W - M.right}" y2="${py}" stroke="rgba(232,242,236,0.08)" stroke-width="1" />`
      );
      const yTickText =
        yKey === "track_error" || yKey === "track_diff" ? `${yv.toFixed(2)}%` : yv.toFixed(2);
      parts.push(
        `<text x="${M.left - 8}" y="${py + 4}" text-anchor="end" fill="#9bb5a8" font-size="11">${yTickText}</text>`
      );
    }

    // Reference crosshairs
    if (xRef >= xMin && xRef <= xMax) {
      const rx = toX(xRef);
      parts.push(
        `<line x1="${rx}" y1="${M.top}" x2="${rx}" y2="${H - M.bottom}" stroke="rgba(212,160,23,0.45)" stroke-dasharray="4 4" stroke-width="1.2" />`
      );
    }
    if (yRef >= yMin && yRef <= yMax) {
      const ry = toY(yRef);
      parts.push(
        `<line x1="${M.left}" y1="${ry}" x2="${W - M.right}" y2="${ry}" stroke="rgba(212,160,23,0.45)" stroke-dasharray="4 4" stroke-width="1.2" />`
      );
    }

    // Axes border & labels
    parts.push(
      `<rect x="${M.left}" y="${M.top}" width="${plotW}" height="${plotH}" fill="none" stroke="rgba(232,242,236,0.22)" />`
    );
    const xAxisTitle = xKey === "base_total_fee" ? "综合费率（管理+托管）" : "管理费率";
    const yAxisTitle =
      yKey === "sharpe_3y"
        ? "近3年夏普比率"
        : yKey === "sharpe_1y"
        ? "近1年夏普比率"
        : yKey === "track_diff"
        ? "跟踪偏离(%)"
        : "跟踪误差(%)";
    parts.push(
      `<text x="${M.left + plotW / 2}" y="${H - 12}" text-anchor="middle" fill="#e8f2ec" font-size="12">${xAxisTitle}（越靠左越便宜）</text>`
    );
    parts.push(
      `<text x="18" y="${M.top + plotH / 2}" text-anchor="middle" fill="#e8f2ec" font-size="12" transform="rotate(-90 18 ${
        M.top + plotH / 2
      })">${yAxisTitle}</text>`
    );

    // Bubbles (draw paused first so buyable sits on top)
    const drawOrder = points.slice().sort((a, b) => {
      const rank = (x) => (x.best_row_kind === "qualifying" ? 2 : x.best_row_kind === "insufficient" ? 1 : 0);
      return rank(a) - rank(b);
    });

    drawOrder.forEach((item) => {
      const cx = toX(item[xKey]);
      const cy = toY(item[yKey]);
      const scale = typeof item.scale_yi === "number" ? item.scale_yi : 10;
      const r = Math.max(7, Math.min(23, 6 + Math.sqrt(Math.max(scale, 0.5)) * 1.55));
      const color = bubbleColor(item);
      const isSelected = q.selectedMother === item.mother_code;
      const opacity = item.best_row_kind === "qualifying" ? 0.92 : 0.72;
      const shortName = String(item.fund_name || "").slice(0, 4);
      parts.push(
        `<g class="q-node" data-mother="${escapeHtml(item.mother_code)}">` +
          `<circle class="q-bubble ${isSelected ? "active" : ""}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(
            1
          )}" r="${r.toFixed(1)}" fill="${color}" fill-opacity="${opacity}" stroke="${
            isSelected ? "#ffffff" : "rgba(232,242,236,0.65)"
          }" stroke-width="${isSelected ? "2.4" : "1.1"}" />` +
          `<text x="${cx.toFixed(1)}" y="${(cy - r - 4).toFixed(
            1
          )}" text-anchor="middle" fill="#e8f2ec" font-size="10.5">${escapeHtml(
            `${shortName} ${item.mother_code}`
          )}</text>` +
          `</g>`
      );
    });

    svg.innerHTML = parts.join("");

    const itemByMother = Object.fromEntries(drawOrder.map((d) => [d.mother_code, d]));
    Array.from(svg.querySelectorAll(".q-node")).forEach((node) => {
      const code = node.dataset.mother;
      const item = itemByMother[code];
      if (!item) {
        return;
      }
      node.addEventListener("mouseenter", (evt) => showTooltip(evt, item));
      node.addEventListener("mousemove", (evt) => showTooltip(evt, item));
      node.addEventListener("mouseleave", hideTooltip);
      node.addEventListener("click", () => {
        state.quadrant.selectedMother = code;
        renderQuadrantChart(items);
        renderQuadrantTable(items);
        const row = els.quadrantTableBody.querySelector(`tr[data-mother="${code}"]`);
        if (row) {
          row.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      });
    });
  }

  function bindQuadrantSortHeaders() {
    if (!els.quadrantTableHead) {
      return;
    }
    Array.from(els.quadrantTableHead.querySelectorAll("th[data-qkey]")).forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.qkey;
        if (state.quadrant.sortKey === key) {
          state.quadrant.sortDir = state.quadrant.sortDir === "asc" ? "desc" : "asc";
        } else {
          state.quadrant.sortKey = key;
          state.quadrant.sortDir = DESC_DEFAULT_KEYS.has(key) ? "desc" : "asc";
        }
        syncQuadrantSortHeaders();
        renderQuadrantTable(filteredQuadrantItems());
      });
    });
  }

  function syncQuadrantSortHeaders() {
    if (!els.quadrantTableHead) {
      return;
    }
    Array.from(els.quadrantTableHead.querySelectorAll("th[data-qkey]")).forEach((th) => {
      th.classList.remove("sorted-asc", "sorted-desc");
      if (th.dataset.qkey === state.quadrant.sortKey) {
        th.classList.add(state.quadrant.sortDir === "asc" ? "sorted-asc" : "sorted-desc");
      }
    });
  }

  function renderQuadrantTable(items) {
    const q = state.quadrant;
    const sorted = sortListBy(items, q.sortKey, q.sortDir, (a, b) => {
      const rankDiff = (a.group_rank ?? 9999) - (b.group_rank ?? 9999);
      if (rankDiff !== 0) {
        return rankDiff;
      }
      const scoreDiff = (b.composite_score ?? -1) - (a.composite_score ?? -1);
      if (scoreDiff !== 0) {
        return scoreDiff;
      }
      return String(a.mother_code).localeCompare(String(b.mother_code));
    });
    if (!sorted.length) {
      els.quadrantTableBody.innerHTML =
        '<tr><td colspan="15" class="empty">当前指数组/筛选条件下无匹配母基金。</td></tr>';
      return;
    }
    els.quadrantTableBody.innerHTML = sorted
      .map((item) => {
        const selectedClass =
          item.mother_code === q.selectedMother ? "row-selected" : "";
        const chips = (item.shares || [])
          .map((s) => {
            const cls =
              s.row_kind === "qualifying"
                ? "ok"
                : s.row_kind === "insufficient"
                ? "warn"
                : "";
            const chipLimit = s.row_kind === "paused" ? "暂停" : s.limit_display;
            return `<span class="q-share-chip ${cls}" title="${escapeHtml(
              `${s.fund_code} ${s.status_display}`
            )}">${escapeHtml(s.fund_code)}:${escapeHtml(chipLimit)}</span>`;
          })
          .join("");
        const bestCellHeader =
          item.best_row_kind === "paused"
            ? '<div><span class="tag-paused">暂停申购</span></div>'
            : `<div><strong>${escapeHtml(item.best_code)}</strong> · ${escapeHtml(
                item.best_limit_display
              )}</div>`;
        const trackDiffTitle = item.track_diff_label
          ? escapeHtml(item.track_diff_label)
          : "无官方跟踪偏离";
        return `
      <tr class="${quadrantRowClass(item)} ${selectedClass}" data-mother="${escapeHtml(
          item.mother_code
        )}">
        <td>${item.group_rank !== null && item.group_rank !== undefined ? escapeHtml(String(item.group_rank)) : "—"}</td>
        <td>${escapeHtml(item.mother_code)}</td>
        <td title="${escapeHtml(item.comment || "")}">${escapeHtml(item.fund_name)}</td>
        <td>${escapeHtml(item.index_type)}</td>
        <td class="q-best-cell">
          ${bestCellHeader}
          <div class="q-share-chips">${chips}</div>
        </td>
        <td>${escapeHtml(item.quota_shared_display || "—")}</td>
        <td>${escapeHtml(item.mgr_fee_display)}</td>
        <td>${escapeHtml(item.base_total_fee_display)}</td>
        <td>${escapeHtml(item.sharpe_3y_display)}</td>
        <td>${escapeHtml(item.sharpe_1y_display)}</td>
        <td>${escapeHtml(item.track_error_display)}</td>
        <td title="${trackDiffTitle}">${escapeHtml(item.track_diff_display || "—")}</td>
        <td title="${escapeHtml(item.launch_date || "")}">${escapeHtml(item.fund_age_display || "—")}</td>
        <td>${escapeHtml(item.scale_display)}</td>
        <td>${item.composite_score !== null && item.composite_score !== undefined ? escapeHtml(item.composite_score) : "—"}</td>
      </tr>`;
      })
      .join("");
  }

  function renderQuadrantAll() {
    renderIndexGroupTabs();
    const items = filteredQuadrantItems();
    renderQuadrantHeaderAndCards();
    renderQuadrantLegend();
    renderQuadrantChart(items);
    syncQuadrantSortHeaders();
    renderQuadrantTable(items);
  }

  async function loadQuadrant() {
    const params = new URLSearchParams({ channel: state.channel });
    try {
      const response = await fetch(`/api/quadrant?${params.toString()}`);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const payload = await response.json();
      state.quadrant.loadedChannel = payload.source_channel || state.channel;
      state.quadrant.asOfDate = payload.as_of_date || "";
      state.quadrant.summary = payload.summary || {};
      state.quadrant.items = Array.isArray(payload.items) ? payload.items : [];
      state.quadrant.indexGroups = Array.isArray(payload.index_groups)
        ? payload.index_groups
        : [];
      state.quadrant.metricsSource = payload.metrics_source || "";
      state.quadrant.metricsUpdatedAt = payload.metrics_updated_at || "";
      if (
        state.quadrant.indexGroups.length &&
        !state.quadrant.indexGroups.some((g) => g.index_type === state.quadrant.indexFilter)
      ) {
        state.quadrant.indexFilter = state.quadrant.indexGroups[0].index_type;
      }
      renderQuadrantAll();
    } catch (err) {
      els.quadrantTableBody.innerHTML = `<tr><td colspan="15" class="empty">四象限数据加载失败：${escapeHtml(
        err.message
      )}</td></tr>`;
    }
  }

  // ==================== 维护与监视清单 ====================

  function renderWatchlistPreview(funds) {
    if (!Array.isArray(funds) || !funds.length) {
      els.watchlistPreview.innerHTML = '<p class="hint">暂无清单</p>';
      return;
    }
    els.watchlistPreview.innerHTML = `
      <ul class="watchlist-names">
        ${funds
          .slice(0, 57)
          .map(
            (fund) =>
              `<li><code>${escapeHtml(fund.fund_code)}</code> ${escapeHtml(
                fund.fund_name || "（无名称）"
              )}</li>`
          )
          .join("")}
      </ul>`;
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
      renderWatchlistPreview(payload.funds || []);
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
      renderWatchlistPreview(payload.funds || []);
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
      defaultHistoryRange();
      await loadHistory();
      if (state.activeView === "quadrant" || state.quadrant.loadedChannel) {
        await loadQuadrant();
      }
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
      const warn = payload.warning ? ` ${payload.warning}` : "";
      els.importStatus.textContent = `完成：写入 ${payload.rows_written} 行（安鑫乐），达标 ${payload.meets_threshold_50 ?? 0}，日期 ${payload.date_min || "—"} ~ ${payload.date_max || "—"}。${warn}`;
      await loadDay();
      defaultHistoryRange();
      await loadHistory();
      if (state.activeView === "quadrant" || state.quadrant.loadedChannel) {
        await loadQuadrant();
      }
    } catch (err) {
      els.importStatus.textContent = `失败：${err.message}`;
    } finally {
      els.importBtn.disabled = false;
    }
  }

  async function refreshMetrics() {
    els.refreshMetricsBtn.disabled = true;
    els.refreshMetricsStatus.textContent = "正在抓取 24 只母基金 F10 指标（约 5~15 秒）…";
    try {
      const response = await fetch("/api/refresh-metrics", { method: "POST" });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || `HTTP ${response.status}`);
      }
      const errCount = Array.isArray(payload.errors) ? payload.errors.length : 0;
      els.refreshMetricsStatus.textContent = `完成：更新 ${payload.count} 只母基金（局部告警 ${errCount} 条），时间 ${formatDateTime(
        payload.updated_at
      )}`;
      if (els.metricsSource) {
        els.metricsSource.textContent = `本地覆盖 (${formatDateTime(payload.updated_at)})`;
      }
      await Promise.all([loadDay(), loadHistory(), loadQuadrant()]);
    } catch (err) {
      els.refreshMetricsStatus.textContent = `失败：${err.message}`;
    } finally {
      els.refreshMetricsBtn.disabled = false;
    }
  }

  let startupPollTimer = null;

  function renderStartupFetchHint(info) {
    if (!els.startupFetchHint || !info) {
      return;
    }
    if (info.status === "running") {
      els.startupFetchHint.textContent = "正在后台抓取今日东财数据，完成后页面会自动刷新…";
      els.startupFetchHint.hidden = false;
      return;
    }
    if (info.status === "error") {
      els.startupFetchHint.textContent = `启动抓取今日东财失败：${info.error || "未知错误"}（可稍后在维护区手动重试）`;
      els.startupFetchHint.hidden = false;
      return;
    }
    if (info.status === "done" && info.rows_written > 0) {
      els.startupFetchHint.textContent = `已完成今日东财抓取（${info.as_of_date || state.today}，写入 ${info.rows_written} 行）。`;
      els.startupFetchHint.hidden = false;
      return;
    }
    els.startupFetchHint.hidden = true;
  }

  function scheduleStartupFetchPoll() {
    if (startupPollTimer) {
      clearTimeout(startupPollTimer);
    }
    startupPollTimer = setTimeout(async () => {
      try {
        const response = await fetch("/api/meta");
        if (!response.ok) {
          return;
        }
        const meta = await response.json();
        const info = meta.startup_fetch;
        renderStartupFetchHint(info);
        if (info && info.status === "running") {
          scheduleStartupFetchPoll();
          return;
        }
        if (meta.archive_ranges) {
          state.archiveRanges = meta.archive_ranges;
        }
        if (info && info.status === "done") {
          defaultHistoryRange();
          await Promise.all([loadDay(), loadHistory(), loadQuadrant()]);
        }
      } catch (_err) {
        // ignore transient poll error
      }
    }, 3000);
  }

  async function boot() {
    let startupInfo = null;
    try {
      const response = await fetch("/api/meta");
      if (response.ok) {
        const meta = await response.json();
        state.today = meta.today || "";
        state.asOfDate = meta.today || "";
        if (meta.archive_ranges) {
          state.archiveRanges = meta.archive_ranges;
        }
        if (meta.threshold_yuan !== undefined) {
          els.cardThreshold.textContent = String(meta.threshold_yuan);
        }
        if (els.metricsSource) {
          const srcLabel = meta.metrics_source === "local_override" ? "本地覆盖" : "基线快照";
          els.metricsSource.textContent = `${srcLabel} (${formatDateTime(meta.metrics_updated_at)})`;
        }
        startupInfo = meta.startup_fetch || null;
      }
    } catch (_err) {
      // ignore; day API 仍可工作
    }
    syncTabs();
    syncViewTabs();
    bindQuadrantSortHeaders();
    defaultHistoryRange();
    if (startupInfo && startupInfo.status === "running") {
      renderStartupFetchHint(startupInfo);
      scheduleStartupFetchPoll();
    } else if (startupInfo && startupInfo.status === "error") {
      renderStartupFetchHint(startupInfo);
    }
    await Promise.all([loadDay(), loadWatchlist(), loadHistory()]);
  }

  els.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      state.channel = tab.dataset.channel;
      state.historySelectedDate = "";
      syncTabs();
      defaultHistoryRange();
      loadDay();
      loadHistory();
      if (state.activeView === "quadrant") {
        loadQuadrant();
      }
    });
  });

  els.viewTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      state.activeView = tab.dataset.view;
      syncViewTabs();
      if (
        state.activeView === "quadrant" &&
        state.quadrant.loadedChannel !== state.channel
      ) {
        loadQuadrant();
      }
    });
  });

  els.dateInput.addEventListener("change", () => {
    state.asOfDate = els.dateInput.value;
    loadDay();
  });

  els.searchInput.addEventListener("input", () => {
    window.clearTimeout(state.searchTimer);
    state.searchTimer = window.setTimeout(() => {
      state.query = els.searchInput.value || "";
      loadDay();
    }, 250);
  });

  els.showAllToggle.addEventListener("change", () => {
    state.mode = els.showAllToggle.checked ? "all" : "threshold";
    loadDay();
  });

  els.historyShowAllToggle.addEventListener("change", () => {
    state.historyMode = els.historyShowAllToggle.checked ? "all" : "threshold";
    loadHistory();
  });

  els.rangeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      applyHistoryRange(btn.dataset.range);
      loadHistory();
    });
  });

  if (els.qModeSelect) {
    els.qModeSelect.addEventListener("change", () => {
      state.quadrant.mode = els.qModeSelect.value;
      renderQuadrantAll();
    });
  }
  if (els.qFeeSelect) {
    els.qFeeSelect.addEventListener("change", () => {
      state.quadrant.feeKey = els.qFeeSelect.value;
      renderQuadrantAll();
    });
  }
  if (els.qStatusSelect) {
    els.qStatusSelect.addEventListener("change", () => {
      state.quadrant.statusFilter = els.qStatusSelect.value;
      renderQuadrantAll();
    });
  }
  if (els.qColorSelect) {
    els.qColorSelect.addEventListener("change", () => {
      state.quadrant.colorBy = els.qColorSelect.value;
      renderQuadrantAll();
    });
  }

  els.fetchEmBtn.addEventListener("click", fetchEm);
  els.importBtn.addEventListener("click", importAnxinle);
  if (els.refreshMetricsBtn) {
    els.refreshMetricsBtn.addEventListener("click", refreshMetrics);
  }
  els.historyLoadBtn.addEventListener("click", loadHistory);
  els.historyExportBtn.addEventListener("click", exportHistoryCsv);
  els.watchlistSaveBtn.addEventListener("click", saveWatchlist);

  boot();
})();
