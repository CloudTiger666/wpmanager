/* 壁纸管理器前端:原生 JS,通过 fetch 调用 /api/*。 */
(function () {
  "use strict";

  var $ = function (sel) { return document.querySelector(sel); };
  var KINDS = ["subscribed", "unsubscribed"];
  var RATING_TONES = { Everyone: "ok", Questionable: "warn", Mature: "danger" };

  var state = {
    tab: "subscribed",
    pages: { subscribed: 1, unsubscribed: 1 },
    pageSize: 20,
    data: { subscribed: null, unsubscribed: null },
    search: "",
    selected: new Set(), // 未订阅栏的选中 ID,翻页后保留
    detail: null,
    debug: false,        // 配置中的调试模式
    showPreview: true,   // 预览图开关(仅调试模式下可关闭)
    preview: {},         // 配置里的 preview 对象(保存时原样带回)
    repkg: {},           // 配置里的解包选项
    extractMode: null,   // 批量解包模式所在的栏("subscribed" / "unsubscribed"),null 表示未开启
    extractSel: new Map(), // 批量解包选中的 ID -> 标题,翻页后保留
    extractPending: [],  // 解包弹窗里等待开始的壁纸 [{id, title}]
    extractFromBatch: false, // 当前待开始的解包来自批量选择(开始后退出批量模式)
    job: null,           // 正在跟踪的解包任务 {id, next, fails, timer}
    loading: 0,          // 进行中的加载数
    listSeq: 0,          // 列表请求序号,丢弃过期响应
  };

  function previewsVisible() { return !state.debug || state.showPreview; }

  /* ---------------------------------------------------------------- 工具 */
  function h(tag, attrs, children) {
    var el = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k.indexOf("on") === 0) el.addEventListener(k.slice(2), v);
      else if (v === true) el.setAttribute(k, "");
      else if (v !== false && v != null) el.setAttribute(k, v);
    });
    (children || []).forEach(function (c) {
      if (c != null) el.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return el;
  }

  /* 错误提示保留到用户手动关闭,其余 3.5 秒后自动消失 */
  function notify(message, kind) {
    var el = h("div", { class: "toast " + (kind || "info"), role: kind === "error" ? "alert" : null }, [
      h("span", { text: message }),
      h("button", { class: "toast-close", "aria-label": "关闭提示", text: "×", onclick: function () { el.remove(); } }),
    ]);
    $("#toasts").appendChild(el);
    if (kind !== "error") setTimeout(function () { el.remove(); }, 3500);
  }

  function api(url, options) {
    return fetch(url, options)
      .then(function (resp) {
        return resp.json().catch(function () { return { success: false, error: "HTTP " + resp.status }; });
      })
      .catch(function () { return { success: false, error: "网络错误,无法连接服务" }; });
  }

  /* 加载态:计数器 + body.loading(列表变暗、顶部进度条);可选地让某个按钮显示忙碌 */
  function withLoading(promise, btn) {
    state.loading++;
    document.body.classList.add("loading");
    $("#load-bar").hidden = false;
    if (btn) btn.classList.add("busy");
    return promise.finally(function () {
      state.loading--;
      if (state.loading <= 0) {
        state.loading = 0;
        document.body.classList.remove("loading");
        $("#load-bar").hidden = true;
      }
      if (btn) btn.classList.remove("busy");
    });
  }

  function busy(btn, promise) {
    btn.classList.add("busy");
    return promise.finally(function () { btn.classList.remove("busy"); });
  }

  function jsonRequest(method, body) {
    return {
      method: method,
      headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    };
  }

  function currentUser() { return $("#user-select").value || "all"; }

  /* ---------------------------------------------------------------- 加载 */
  function listParams() {
    var p = new URLSearchParams();
    p.set("user", currentUser());
    if (state.search) p.set("search", state.search);
    if ($("#type-select").value) p.set("wallpaper_type", $("#type-select").value);
    if ($("#rating-select").value) p.set("content_rating", $("#rating-select").value);
    if ($("#favorite-select").value) p.set("favorite", $("#favorite-select").value);
    p.set("subscribed_page", state.pages.subscribed);
    p.set("unsubscribed_page", state.pages.unsubscribed);
    p.set("page_size", state.pageSize);
    return p;
  }

  function loadList() {
    var seq = ++state.listSeq;
    KINDS.forEach(function (kind) {
      var grid = $("#grid-" + kind);
      grid.setAttribute("aria-busy", "true");
      if (state.data[kind]) return;
      grid.innerHTML = "";
      for (var i = 0; i < 10; i++) grid.appendChild(skeletonCard());
    });
    return api("/api/wallpapers?" + listParams().toString()).then(function (res) {
      if (seq !== state.listSeq) return; // 已有更新的请求,丢弃过期结果
      KINDS.forEach(function (kind) { $("#grid-" + kind).setAttribute("aria-busy", "false"); });
      if (!res.success) {
        notify("加载列表失败: " + (res.error || "未知错误"), "error");
        KINDS.forEach(function (kind) {
          if (state.data[kind]) return;
          var grid = $("#grid-" + kind);
          grid.innerHTML = "";
          grid.appendChild(h("div", { class: "empty" }, [h("strong", { text: "加载失败,请点击刷新重试" })]));
        });
        return;
      }
      KINDS.forEach(function (kind) {
        var col = res.data[kind];
        state.data[kind] = col;
        state.pages[kind] = col.page;
        $("#badge-" + kind).textContent = col.total;
        renderGrid(kind);
        renderPager(kind);
      });
      updateSelectAll();
    });
  }

  function loadStats() {
    return api("/api/stats?user=" + encodeURIComponent(currentUser())).then(function (res) {
      if (!res.success) return;
      var d = res.data;
      $("#st-total-size").textContent = d.total.size_formatted;
      $("#st-sub-size").textContent = d.subscribed.size_formatted;
      $("#st-unsub-size").textContent = d.unsubscribed.size_formatted;
      $("#st-free-size").textContent = d.unsubscribed.size_formatted;
      $("#st-total-count").textContent = d.total.count;
      $("#st-sub-count").textContent = d.subscribed.count;
      $("#st-unsub-count").textContent = d.unsubscribed.count;
      var total = d.total.size || 0;
      var subPct = total ? (d.subscribed.size / total) * 100 : 0;
      $("#ratio-sub").style.width = subPct + "%";
      $("#ratio-unsub").style.width = total ? 100 - subPct + "%" : "0%";
      var unsubPct = total ? 100 - subPct : 0;
      $("#ratio-sub").title = "已订阅 " + subPct.toFixed(1) + "%";
      $("#ratio-unsub").title = "未订阅 " + unsubPct.toFixed(1) + "%";
      $("#ratio-sub-pct").textContent = subPct.toFixed(1) + "%";
      $("#ratio-unsub-pct").textContent = unsubPct.toFixed(1) + "%";
    });
  }

  function loadPaths() {
    return api("/api/steam-paths").then(function (res) {
      var box = $("#path-hint");
      if (!res.success) { box.hidden = true; return; }
      var d = res.data;
      var text = "";
      if (d.using_fallback) {
        text = "配置的 userdata 目录不存在,已自动使用: " + (d.actual_userdata_path || "(未检测到)");
      } else if (!d.actual_userdata_path) {
        text = "未找到 Steam userdata 目录,所有壁纸将显示为未订阅。";
      }
      box.textContent = text;
      box.hidden = !text;
    });
  }

  function loadUsers() {
    return api("/api/users").then(function (res) {
      var select = $("#user-select");
      var previous = select.value;
      select.innerHTML = "";
      select.appendChild(h("option", { value: "all", text: "所有用户" }));
      (res.success ? res.data : []).forEach(function (u) {
        select.appendChild(h("option", { value: u.id, text: "用户 " + u.id }));
      });
      select.value = Array.prototype.some.call(select.options, function (o) { return o.value === previous; })
        ? previous
        : "all";
    });
  }

  function refreshAll() {
    return withLoading(Promise.all([loadList(), loadStats(), loadPaths()]));
  }

  function resetPages() { state.pages.subscribed = 1; state.pages.unsubscribed = 1; }

  /* ---------------------------------------------------------------- 渲染 */
  function skeletonCard() {
    return h("div", { class: "card skeleton", "aria-hidden": "true" }, [
      h("div", { class: "thumb" }),
      h("div", { class: "card-body" }, [h("div", { class: "sk-line" }), h("div", { class: "sk-line short" })]),
    ]);
  }

  function filtersActive() {
    return !!(state.search || $("#type-select").value || $("#rating-select").value || $("#favorite-select").value);
  }

  function clearFilters() {
    state.search = "";
    $("#search-input").value = "";
    $("#type-select").value = "";
    $("#rating-select").value = "";
    $("#favorite-select").value = "";
    resetPages();
    refreshAll();
  }

  function renderGrid(kind) {
    var grid = $("#grid-" + kind);
    grid.innerHTML = "";
    var items = state.data[kind].wallpapers;
    if (!items.length) {
      grid.appendChild(
        h("div", { class: "empty" }, [
          h("strong", { text: "没有找到壁纸" }),
          h("span", { text: "当前分类下暂无壁纸数据" }),
          filtersActive() ? h("button", { class: "btn", text: "清除筛选条件", onclick: clearFilters }) : null,
        ])
      );
      return;
    }
    items.forEach(function (item) { grid.appendChild(renderCard(kind, item)); });
  }

  function renderCard(kind, item) {
    var thumb = h("div", { class: "thumb" });
    if (!previewsVisible()) {
      thumb.appendChild(h("span", { class: "nopreview", text: "预览已隐藏" }));
    } else if (item.preview_available) {
      thumb.appendChild(h("img", { src: "/api/wallpapers/" + item.id + "/preview", loading: "lazy", alt: item.title }));
    } else {
      thumb.appendChild(h("span", { class: "nopreview", text: "无预览" }));
    }
    var card = h("div", { class: "card", "data-id": item.id, tabindex: 0, role: "button", "aria-label": item.title }, [
      thumb,
      h("div", { class: "card-body" }, [
        h("div", { class: "title", title: item.title, text: item.title }),
        h("div", { class: "meta" }, [
          h("span", { class: "size", text: item.size_formatted }),
          h("span", { class: "chip", text: item.type_label }),
          h("span", { class: "chip " + (RATING_TONES[item.content_rating] || ""), text: item.content_rating_label }),
        ]),
      ]),
    ]);
    if (state.extractMode === kind) {
      // 批量解包模式:只有场景壁纸能选,其余变暗
      if (item.type === "scene") {
        var exBox = h("input", { type: "checkbox", class: "card-check", "aria-label": "选择解包 " + item.title });
        exBox.checked = state.extractSel.has(item.id);
        exBox.addEventListener("click", function (e) { e.stopPropagation(); });
        exBox.addEventListener("change", function () {
          if (exBox.checked) state.extractSel.set(item.id, item.title); else state.extractSel.delete(item.id);
          updateExtractBar();
        });
        card.appendChild(h("label", { class: "card-check-wrap", onclick: function (e) { e.stopPropagation(); } }, [exBox]));
      } else {
        card.classList.add("not-extractable");
        card.title = "只有场景类型的壁纸可以解包";
      }
    } else if (kind === "unsubscribed") {
      var box = h("input", { type: "checkbox", class: "card-check" });
      box.checked = state.selected.has(item.id);
      box.addEventListener("click", function (e) { e.stopPropagation(); });
      box.addEventListener("change", function () {
        if (box.checked) state.selected.add(item.id); else state.selected.delete(item.id);
        updateSelectAll();
      });
      card.appendChild(h("label", { class: "card-check-wrap", onclick: function (e) { e.stopPropagation(); } }, [box]));
    }
    card.addEventListener("click", function () { openDetail(item.id); });
    card.addEventListener("keydown", function (e) {
      if (e.target === card && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openDetail(item.id); }
    });
    return card;
  }

  function renderPager(kind) {
    var col = state.data[kind];
    var pager = $("#pager-" + kind);
    pager.innerHTML = "";
    var page = col.page, pages = col.total_pages;
    function go(p) {
      p = Math.max(1, Math.min(pages, p));
      if (p === page) return;
      state.pages[kind] = p;
      refreshAll();
    }
    function btn(label, target, disabled, active) {
      return h("button", {
        class: "page-btn" + (active ? " active" : ""),
        text: label,
        disabled: disabled,
        onclick: function () { go(target); },
      });
    }
    pager.appendChild(btn("首页", 1, page === 1));
    pager.appendChild(btn("上一页", page - 1, page === 1));
    var start = Math.max(1, page - 2), end = Math.min(pages, start + 4);
    start = Math.max(1, end - 4);
    for (var p = start; p <= end; p++) pager.appendChild(btn(String(p), p, false, p === page));
    pager.appendChild(btn("下一页", page + 1, page === pages));
    pager.appendChild(btn("尾页", pages, page === pages));

    var sizeSelect = h("select", { class: "page-size", title: "每页条数" });
    [10, 20, 50].forEach(function (n) {
      var o = h("option", { value: n, text: n + " 条" });
      if (n === state.pageSize) o.selected = true;
      sizeSelect.appendChild(o);
    });
    sizeSelect.addEventListener("change", function () {
      state.pageSize = parseInt(sizeSelect.value, 10);
      resetPages();
      refreshAll();
    });
    pager.appendChild(sizeSelect);

    var jump = h("input", { type: "number", class: "page-jump", min: 1, max: pages, value: page });
    var jumpToPage = function () {
      var v = parseInt(jump.value, 10);
      if (isNaN(v)) return;
      state.pages[kind] = Math.max(1, Math.min(pages, v));
      refreshAll();
    };
    jump.addEventListener("keydown", function (e) { if (e.key === "Enter") jumpToPage(); });
    pager.appendChild(jump);
    pager.appendChild(h("button", { class: "page-btn", text: "跳转", onclick: jumpToPage }));

    var from = col.total ? (page - 1) * state.pageSize + 1 : 0;
    var to = col.total ? Math.min(page * state.pageSize, col.total) : 0;
    pager.appendChild(h("span", { class: "range", text: "第 " + from + "-" + to + " 条，共 " + col.total + " 条" }));
  }

  function updateSelectAll() {
    var box = $("#select-all");
    var col = state.data.unsubscribed;
    var pageIds = col ? col.wallpapers.map(function (w) { return w.id; }) : [];
    var onPage = pageIds.filter(function (id) { return state.selected.has(id); }).length;
    var total = state.selected.size;
    var all = pageIds.length > 0 && onPage === pageIds.length && total === onPage;
    box.checked = all;
    box.indeterminate = !all && total > 0;
    var count = $("#selected-count");
    count.textContent = "已选 " + total + " 个";
    count.hidden = total === 0;
  }

  /* ---------------------------------------------------------------- 标签页 */
  function switchTab(tab) {
    if (state.extractMode && state.extractMode !== tab) exitExtractMode();
    state.tab = tab;
    document.querySelectorAll(".tab").forEach(function (t) {
      t.classList.toggle("active", t.dataset.tab === tab);
      t.setAttribute("aria-selected", String(t.dataset.tab === tab));
    });
    KINDS.forEach(function (k) { $("#pane-" + k).hidden = k !== tab; });
  }

  /* ---------------------------------------------------------------- 弹窗 */
  /* 打开时焦点移入并限制在弹窗内,关闭后回到触发它的控件 */
  var modalOpener = null;

  function focusables(m) {
    return Array.prototype.filter.call(
      m.querySelectorAll("button, input, select, textarea, a[href], [tabindex]:not([tabindex='-1'])"),
      function (el) { return !el.disabled && el.offsetParent !== null; }
    );
  }

  function openModal(m) {
    if (m.hidden) modalOpener = document.activeElement;
    m.hidden = false;
    var first = m.querySelector("input, select") || focusables(m)[0];
    if (first) first.focus();
  }

  function closeModal(m) {
    if (m.hidden) return;
    m.querySelectorAll("video").forEach(function (v) {
      v.pause();
      v.removeAttribute("src");
      v.load();
    });
    m.hidden = true;
    var target = modalOpener && document.contains(modalOpener) ? modalOpener : $("#tabs");
    modalOpener = null;
    target.focus();
  }

  function trapFocus(m, e) {
    var items = focusables(m);
    if (!items.length) return;
    var first = items[0], last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }

  /* ---------------------------------------------------------------- 删除 */
  function deleteIds(ids) {
    var ok = 0;
    return ids
      .reduce(function (chain, id) {
        return chain.then(function () {
          return api("/api/wallpapers/" + encodeURIComponent(id), { method: "DELETE" }).then(function (res) {
            if (res.success) { ok++; state.selected.delete(id); state.extractSel.delete(id); }
          });
        });
      }, Promise.resolve())
      .then(function () {
        notify("成功删除 " + ok + " 个壁纸", ok === ids.length ? "success" : "warning");
        return Promise.all([loadUsers(), refreshAll()]);
      });
  }

  function removeSelected() {
    var ids = Array.from(state.selected);
    if (!ids.length) { notify("请先选择要删除的壁纸", "warning"); return; }
    if (!confirm("确定要删除选中的 " + ids.length + " 个壁纸吗？此操作不可撤销！")) return;
    deleteIds(ids);
  }

  function deleteAllOnPage() {
    var ids = state.data.unsubscribed.wallpapers.map(function (w) { return w.id; });
    if (!ids.length) { notify("当前页没有可删除的壁纸", "warning"); return; }
    if (!confirm("确定要删除所有 " + ids.length + " 个未订阅壁纸吗？此操作不可撤销！")) return;
    deleteIds(ids);
  }

  /* ---------------------------------------------------------------- 详情 */
  function openDetail(id) {
    api("/api/wallpapers/" + id).then(function (res) {
      if (!res.success) { notify("加载详情失败: " + (res.error || ""), "error"); return; }
      var w = res.data;
      state.detail = w;
      var prev = $("#detail-preview");
      prev.innerHTML = "";
      if (previewsVisible() && w.type === "video" && w.media_available) {
        prev.appendChild(h("video", {
          controls: true,
          preload: "metadata",
          src: "/api/wallpapers/" + w.id + "/media",
        }));
      } else {
        prev.appendChild(
          !previewsVisible()
            ? h("span", { class: "nopreview", text: "预览已隐藏" })
            : w.preview_available
            ? h("img", { src: "/api/wallpapers/" + w.id + "/preview", alt: w.title })
            : h("span", { class: "nopreview", text: "无预览" })
        );
      }
      var list = $("#detail-list");
      list.innerHTML = "";
      function row(label, value) {
        list.appendChild(h("dt", { text: label }));
        list.appendChild(h("dd", {}, [typeof value === "string" ? document.createTextNode(value) : value]));
      }
      $("#detail-title").textContent = w.title;
      row("ID", w.id);
      if (w.workshop_url) {
        row("工坊页面", h("a", { href: w.workshop_url, title: w.workshop_url, text: "在 Steam 中打开" }));
      }
      row("大小", w.size_formatted);
      row("类型", w.type_label);
      row("年龄分级", w.content_rating_label);
      row("状态", w.subscribed ? "已订阅" : "未订阅");
      row("路径", h("span", { class: "path" }, [
        h("code", { text: w.path }),
        h("button", { class: "btn small", text: "复制", onclick: function () {
          if (navigator.clipboard) navigator.clipboard.writeText(w.path).then(function () { notify("已复制路径", "success"); });
        } }),
      ]));
      var subs = w.subscription_details || [];
      row("订阅详情", subs.length
        ? h("ul", { class: "subs" }, subs.map(function (s) {
            return h("li", { text: "用户 " + s.user_id + " · 订阅时间 " + formatTime(s.time_subscribed) + " · " + (s.is_active ? "活跃" : "本地已禁用") });
          }))
        : "无用户订阅记录");
      $("#btn-extract").hidden = w.type !== "scene";
      openModal($("#detail-modal"));
    });
  }

  function formatTime(ts) {
    var n = Number(ts);
    if (!ts || isNaN(n)) return ts || "Unknown";
    return new Date(n * 1000).toLocaleString();
  }

  function deleteFromDetail() {
    var w = state.detail;
    if (!w) return;
    var warn = w.subscribed ? "\n注意:该壁纸仍处于订阅状态,Steam 之后可能重新下载它。" : "";
    if (!confirm("确定要删除壁纸「" + w.title + "」吗?此操作不可撤销!" + warn)) return;
    api("/api/wallpapers/" + encodeURIComponent(w.id), { method: "DELETE" }).then(function (res) {
      if (res.success) {
        state.selected.delete(w.id);
        state.extractSel.delete(w.id);
        notify("成功删除 1 个壁纸", "success");
        closeModal($("#detail-modal"));
        Promise.all([loadUsers(), refreshAll()]);
      } else {
        notify(res.message || "删除失败", "error");
      }
    });
  }

  function openDetailFolder() {
    if (!state.detail) return;
    api("/api/wallpapers/" + state.detail.id + "/open-folder", { method: "POST" }).then(function (res) {
      notify(res.message || (res.success ? "已打开" : "打开失败"), res.success ? "success" : "error");
    });
  }

  /* ---------------------------------------------------------------- 解包(RePKG) */
  var STATUS_CHIPS = {
    pending: ["等待中", ""], running: ["解包中", ""], ok: ["完成", "ok"],
    failed: ["失败", "danger"], skipped: ["跳过", "warn"], cancelled: ["已取消", "warn"],
  };

  /* 批量模式:进入后只有场景壁纸出现勾选框 */
  function extractBar(kind) { return document.querySelector('[data-extract-bar="' + kind + '"]'); }

  function enterExtractMode(kind) {
    state.extractMode = kind;
    state.extractSel = new Map();
    extractBar(kind).hidden = false;
    document.querySelector('[data-extract-enter="' + kind + '"]').hidden = true;
    renderGrid(kind);
    updateExtractBar();
  }

  function exitExtractMode() {
    var kind = state.extractMode;
    if (!kind) return;
    state.extractMode = null;
    state.extractSel = new Map();
    extractBar(kind).hidden = true;
    document.querySelector('[data-extract-enter="' + kind + '"]').hidden = false;
    if (state.data[kind]) renderGrid(kind);
  }

  function pageScenes(kind) {
    var col = state.data[kind];
    return col ? col.wallpapers.filter(function (w) { return w.type === "scene"; }) : [];
  }

  function updateExtractBar() {
    var kind = state.extractMode;
    if (!kind) return;
    var scenes = pageScenes(kind);
    var onPage = scenes.filter(function (w) { return state.extractSel.has(w.id); }).length;
    var all = document.querySelector('[data-extract-all="' + kind + '"]');
    all.checked = scenes.length > 0 && onPage === scenes.length;
    all.indeterminate = !all.checked && onPage > 0;
    all.disabled = scenes.length === 0;
    document.querySelector('[data-extract-count="' + kind + '"]').textContent = "已选 " + state.extractSel.size + " 个";
  }

  function toggleExtractAll(kind, checked) {
    pageScenes(kind).forEach(function (w) {
      if (checked) state.extractSel.set(w.id, w.title); else state.extractSel.delete(w.id);
    });
    renderGrid(kind);
    updateExtractBar();
  }

  function startBatchExtract(kind) {
    var items = [];
    state.extractSel.forEach(function (title, id) { items.push({ id: id, title: title }); });
    if (!items.length) { notify("请先勾选要解包的场景壁纸", "warning"); return; }
    state.extractFromBatch = true;
    openExtract(items);
  }

  /* 弹窗 */
  function renderExtractItems(items) {
    var ul = $("#extract-items");
    ul.innerHTML = "";
    items.forEach(function (it) {
      var chip = STATUS_CHIPS[it.status] || STATUS_CHIPS.pending;
      ul.appendChild(h("li", {}, [
        h("span", { class: "chip " + chip[1], text: chip[0] }),
        h("span", { class: "ex-title", title: (it.title || "") + " (" + it.id + ")", text: (it.title || "ID: " + it.id) + " · " + it.id }),
        it.message ? h("span", { class: "ex-msg", text: it.message }) : null,
      ]));
    });
  }

  function outputHint(items) {
    items = items || state.extractPending;
    if (items.length === 1) return "该壁纸目录下的 extracted 文件夹";
    return "每张壁纸自己的目录下的 extracted 文件夹";
  }

  /* 开始前:显示选项和将要解包的壁纸 */
  function showExtractSetup() {
    var items = state.extractPending;
    var r = state.repkg;
    $("#extract-title").textContent = items.length === 1 ? "解包:" + (items[0].title || items[0].id) : "批量解包场景壁纸";
    $("#extract-summary").textContent = "将解包 " + items.length + " 个场景壁纸(解出 scene.pkg 里的文件,并把 TEX 转成图片)。解包由 RePKG 完成。";
    $("#ex-copy").checked = r.copy_project !== false;
    $("#ex-overwrite").checked = !!r.overwrite;
    $("#ex-notex").checked = !!r.no_tex_convert;
    $("#ex-only").value = r.only_exts || "";
    $("#ex-ignore").value = r.ignore_exts || "";
    $("#extract-options").hidden = false;
    $("#extract-outdir").textContent = outputHint();
    renderExtractItems(items.map(function (it) { return { id: it.id, title: it.title, status: "pending", message: "" }; }));
    $("#extract-log").hidden = true;
    $("#extract-log").textContent = "";
    $("#btn-extract-start").hidden = false;
    $("#btn-extract-cancel").hidden = true;
    $("#btn-extract-open").hidden = true;
  }

  /* 运行中/结束后:隐藏选项,显示进度和日志 */
  function showExtractRun(running) {
    $("#extract-options").hidden = true;
    $("#extract-log").hidden = false;
    $("#btn-extract-start").hidden = true;
    $("#btn-extract-cancel").hidden = !running;
    $("#btn-extract-open").hidden = running;
  }

  function applyJob(data) {
    var log = $("#extract-log");
    if (data.log.length) {
      var atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
      log.textContent += data.log.join("\n") + "\n";
      if (atBottom) log.scrollTop = log.scrollHeight;
    }
    state.job.next = data.next;
    $("#extract-outdir").textContent = data.items.length === 1 ? data.items[0].dir : outputHint(data.items);
    $("#extract-title").textContent = data.items.length === 1
      ? "解包:" + (data.items[0].title || data.items[0].id)
      : "批量解包场景壁纸(" + data.items.length + " 个)";
    var c = data.counts || {};
    var done = (c.ok || 0) + (c.failed || 0) + (c.skipped || 0) + (c.cancelled || 0);
    $("#extract-summary").textContent = data.status === "running"
      ? "正在解包… 已处理 " + done + " / " + data.items.length
      : data.status === "cancelled" ? "任务已取消。" : "任务已结束。";
    renderExtractItems(data.items);
  }

  function finishJob(data) {
    showExtractRun(false);
    var c = data.counts || {};
    if (data.status === "cancelled") {
      notify("解包已取消", "warning");
    } else {
      var text = "解包完成:成功 " + (c.ok || 0) + ",失败 " + (c.failed || 0) + ",跳过 " + (c.skipped || 0);
      notify(text, !c.failed && c.ok ? "success" : "warning");
    }
    $("#btn-extract-open").hidden = data.items.length !== 1 || !(c.ok || c.failed || c.cancelled);
  }

  function pollExtract() {
    var job = state.job;
    if (!job) return;
    api("/api/extract/" + job.id + "?since=" + job.next).then(function (res) {
      if (state.job !== job) return; // 已经换成别的任务
      if (!res.success) {
        job.fails++;
        if (job.fails >= 5) {
          state.job = null;
          showExtractRun(false);
          $("#btn-extract-open").hidden = true;
          notify("无法获取解包进度: " + (res.error || "未知错误"), "error");
        } else {
          job.timer = setTimeout(pollExtract, 1000);
        }
        return;
      }
      job.fails = 0;
      applyJob(res.data);
      if (res.data.status === "running") job.timer = setTimeout(pollExtract, 500);
      else finishJob(res.data);
    });
  }

  function attachJob(data) {
    if (state.job && state.job.timer) clearTimeout(state.job.timer);
    state.job = { id: data.id, next: 0, fails: 0, timer: null };
    $("#extract-log").textContent = "";
    showExtractRun(data.status === "running");
    applyJob(data);
    if (data.status === "running") state.job.timer = setTimeout(pollExtract, 500);
    else finishJob(data);
  }

  /* 入口:单个(详情)和批量共用。同一时间只有一个任务,已有任务在跑时直接显示它 */
  function openExtract(items) {
    api("/api/extract/current").then(function (res) {
      if (res.success && res.data.status === "running") {
        notify("已有解包任务正在运行,显示它的进度", "info");
        attachJob(res.data);
      } else {
        state.extractPending = items;
        showExtractSetup();
      }
      openModal($("#extract-modal"));
    });
  }

  function startExtract() {
    var opts = {
      copy_project: $("#ex-copy").checked,
      overwrite: $("#ex-overwrite").checked,
      no_tex_convert: $("#ex-notex").checked,
      only_exts: $("#ex-only").value.trim(),
      ignore_exts: $("#ex-ignore").value.trim(),
    };
    var ids = state.extractPending.map(function (it) { return it.id; });
    busy($("#btn-extract-start"), api("/api/extract", jsonRequest("POST", { ids: ids, options: opts }))).then(function (res) {
      if (!res.success) { notify("解包失败: " + (res.error || "未知错误"), "error"); return; }
      state.repkg = Object.assign({}, state.repkg, opts); // 下次打开时沿用这次的选项
      api("/api/config", jsonRequest("POST", { repkg: opts }));
      attachJob(res.data);
      if (state.extractMode && state.extractFromBatch) exitExtractMode(); // 选中的壁纸已交给任务
    });
  }

  function cancelExtract() {
    if (!state.job) return;
    busy($("#btn-extract-cancel"), api("/api/extract/" + state.job.id, { method: "DELETE" })).then(function (res) {
      if (!res.success) notify("取消失败: " + (res.error || ""), "error");
      // 状态由轮询刷新
    });
  }

  function openExtractOutput() {
    if (!state.job) return;
    api("/api/extract/" + state.job.id + "/open-output", { method: "POST" }).then(function (res) {
      notify(res.success ? "已打开输出目录" : "打开输出目录失败", res.success ? "success" : "error");
    });
  }

  function extractFromDetail() {
    var w = state.detail;
    if (!w) return;
    state.extractFromBatch = false;
    closeModal($("#detail-modal"));
    openExtract([{ id: w.id, title: w.title }]);
  }

  /* ---------------------------------------------------------------- 搜索 */
  function doSearch() {
    state.search = $("#search-input").value.trim();
    resetPages();
    if (state.search) {
      api("/api/search-history", jsonRequest("POST", { keyword: state.search }));
    }
    $("#history-menu").hidden = true;
    busy($("#btn-search"), refreshAll());
  }

  function toggleHistory() {
    var menu = $("#history-menu");
    if (!menu.hidden) { menu.hidden = true; return; }
    api("/api/search-history").then(function (res) {
      menu.innerHTML = "";
      var items = res.success ? res.data : [];
      if (!items.length) {
        menu.appendChild(h("div", { class: "history-empty", text: "暂无搜索历史" }));
      } else {
        items.forEach(function (kw) {
          menu.appendChild(h("div", { class: "history-item", text: kw, onclick: function () {
            $("#search-input").value = kw;
            doSearch();
          } }));
        });
        menu.appendChild(h("div", { class: "history-clear", text: "清空历史", onclick: function () {
          api("/api/search-history", { method: "DELETE" }).then(function () { menu.hidden = true; });
        } }));
      }
      menu.hidden = false;
    });
  }

  /* ---------------------------------------------------------------- 导出 */
  function exportList(kind) {
    api("/api/wallpapers?" + WPExport.buildExportQuery(state.search, currentUser())).then(function (res) {
      if (!res.success) { notify("导出失败: " + (res.error || "未知错误"), "error"); return; }
      var items = res.data[kind].wallpapers;
      if (!items.length) { notify("没有可导出的数据", "warning"); return; }
      var blob = new Blob([WPExport.BOM + WPExport.buildCsv(items)], { type: WPExport.MIME });
      var url = URL.createObjectURL(blob);
      var a = h("a", { href: url, download: WPExport.filename(kind) });
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      notify("成功导出 " + items.length + " 条数据", "success");
    });
  }

  /* ---------------------------------------------------------------- 预览开关 */
  function applyConfigState(c) {
    state.debug = !!(c.server && c.server.debug);
    state.preview = c.preview && typeof c.preview === "object" ? c.preview : {};
    state.showPreview = state.preview.show !== false;
    state.repkg = c.repkg && typeof c.repkg === "object" ? c.repkg : {};
    $("#preview-toggle-wrap").hidden = !state.debug;
    $("#preview-toggle").checked = state.showPreview;
  }

  function loadConfigState() {
    return api("/api/config").then(function (res) {
      if (res.success) applyConfigState(res.data);
    });
  }

  function onPreviewToggle(e) {
    var show = e.target.checked;
    var next = Object.assign({}, state.preview, { show: show });
    state.showPreview = show;
    state.preview = next;
    KINDS.forEach(function (k) { if (state.data[k]) renderGrid(k); });
    api("/api/config", jsonRequest("POST", { preview: next })).then(function (res) {
      if (!res.success) notify("保存预览设置失败: " + (res.error || ""), "error");
    });
  }

  /* ---------------------------------------------------------------- 主题 */
  function currentTheme() { return document.documentElement.dataset.theme === "dark" ? "dark" : "light"; }

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    var label = theme === "dark" ? "切换到明亮模式" : "切换到暗色模式";
    $("#btn-theme").setAttribute("aria-label", label);
    $("#btn-theme").title = label;
  }

  function toggleTheme() {
    var next = currentTheme() === "dark" ? "light" : "dark";
    applyTheme(next);
    api("/api/config", jsonRequest("POST", { theme: next })).then(function (res) {
      if (!res.success) notify("保存主题设置失败: " + (res.error || ""), "error");
    });
  }

  /* ---------------------------------------------------------------- 路径查找/选择 */
  function detectLibrary() {
    var btn = $("#btn-detect-library");
    busy(btn, api("/api/detect-paths")).then(function (res) {
      if (!res.success) { notify("查找失败: " + (res.error || ""), "error"); return; }
      var dirs = res.data.content_dirs || [];
      var list = $("#cfg-library-candidates");
      list.innerHTML = "";
      dirs.forEach(function (d) { list.appendChild(h("option", { value: d })); });
      if (!dirs.length) {
        notify("没有自动找到内容目录,请点「浏览…」手动选择", "warning");
        return;
      }
      $("#cfg-library").value = dirs[0];
      notify(dirs.length > 1
        ? "找到 " + dirs.length + " 个内容目录,已填入第一个;点输入框可在下拉中选择其他"
        : "已找到内容目录", "success");
    });
  }

  function browseDirectory(kind, input, btn) {
    notify("已打开文件夹选择框,请在弹出的窗口中选择", "info");
    busy(btn, api("/api/browse-directory", jsonRequest("POST", { kind: kind, initial: input.value.trim() })))
      .then(function (res) {
        if (!res.success) { notify(res.error || "无法打开目录选择对话框", "error"); return; }
        if (res.data.cancelled) return;
        input.value = res.data.path;
        if (res.data.resolved) {
          notify("已选择: " + res.data.path, "success");
        } else {
          notify(kind === "content"
            ? "所选目录下没有找到 workshop/content/431960,已按原样填入,请确认"
            : "所选目录下没有找到 userdata,已按原样填入,请确认", "warning");
        }
      });
  }

  /* ---------------------------------------------------------------- 配置 */
  function openConfig() {
    api("/api/config").then(function (res) {
      if (!res.success) { notify("读取配置失败", "error"); return; }
      var c = res.data;
      $("#cfg-library").value = c.steam_library_path;
      $("#cfg-userdata").value = c.steam_userdata_path;
      $("#cfg-port").value = c.server.port;
      $("#cfg-debug").checked = !!c.server.debug;
      openModal($("#config-modal"));
    });
  }

  function submitConfig() {
    var port = parseInt($("#cfg-port").value, 10);
    if (isNaN(port) || port < 1 || port > 65535) { notify("端口无效", "error"); return; }
    var body = {
      steam_library_path: $("#cfg-library").value.trim(),
      steam_userdata_path: $("#cfg-userdata").value.trim(),
      server: { host: "127.0.0.1", port: port, debug: $("#cfg-debug").checked },
    };
    busy($("#btn-config-save"), api("/api/config", jsonRequest("POST", body))).then(function (res) {
      if (!res.success) { notify("保存失败: " + (res.error || ""), "error"); return; }
      notify(res.message || "配置保存成功", "success");
      closeModal($("#config-modal"));
      state.selected.clear();
      resetPages();
      loadConfigState().then(function () { return Promise.all([loadUsers(), refreshAll()]); });
    });
  }

  /* ---------------------------------------------------------------- 事件 */
  function bind() {
    document.querySelectorAll(".tab").forEach(function (t) {
      t.addEventListener("click", function () { switchTab(t.dataset.tab); });
    });
    $("#btn-refresh").addEventListener("click", function () { Promise.all([loadUsers(), refreshAll()]); });
    applyTheme(currentTheme());
    $("#btn-theme").addEventListener("click", toggleTheme);
    $("#btn-config").addEventListener("click", openConfig);
    $("#preview-toggle").addEventListener("change", onPreviewToggle);
    $("#btn-config-save").addEventListener("click", submitConfig);
    $("#btn-detect-library").addEventListener("click", detectLibrary);
    $("#btn-browse-library").addEventListener("click", function (e) {
      browseDirectory("content", $("#cfg-library"), e.currentTarget);
    });
    $("#btn-browse-userdata").addEventListener("click", function (e) {
      browseDirectory("userdata", $("#cfg-userdata"), e.currentTarget);
    });
    document.querySelectorAll("[data-extract-enter]").forEach(function (b) {
      b.addEventListener("click", function () { enterExtractMode(b.dataset.extractEnter); });
    });
    document.querySelectorAll("[data-extract-exit]").forEach(function (b) {
      b.addEventListener("click", exitExtractMode);
    });
    document.querySelectorAll("[data-extract-start]").forEach(function (b) {
      b.addEventListener("click", function () { startBatchExtract(b.dataset.extractStart); });
    });
    document.querySelectorAll("[data-extract-all]").forEach(function (b) {
      b.addEventListener("change", function () { toggleExtractAll(b.dataset.extractAll, b.checked); });
    });
    $("#btn-extract").addEventListener("click", extractFromDetail);
    $("#btn-extract-start").addEventListener("click", startExtract);
    $("#btn-extract-cancel").addEventListener("click", cancelExtract);
    $("#btn-extract-open").addEventListener("click", openExtractOutput);
    $("#btn-search").addEventListener("click", doSearch);
    $("#search-input").addEventListener("keydown", function (e) { if (e.key === "Enter") doSearch(); });
    $("#btn-history").addEventListener("click", toggleHistory);
    document.addEventListener("click", function (e) {
      if (!e.target.closest(".search-box")) $("#history-menu").hidden = true;
    });
    ["#user-select", "#type-select", "#rating-select", "#favorite-select"].forEach(function (sel) {
      $(sel).addEventListener("change", function () {
        if (sel === "#user-select") state.selected.clear();
        resetPages();
        refreshAll();
      });
    });
    $("#select-all").addEventListener("change", function (e) {
      state.data.unsubscribed.wallpapers.forEach(function (w) {
        if (e.target.checked) state.selected.add(w.id); else state.selected.delete(w.id);
      });
      renderGrid("unsubscribed");
      updateSelectAll();
    });
    $("#btn-delete-selected").addEventListener("click", removeSelected);
    $("#btn-delete-all").addEventListener("click", deleteAllOnPage);
    document.querySelectorAll("[data-export]").forEach(function (b) {
      b.addEventListener("click", function () { exportList(b.dataset.export); });
    });
    $("#btn-open-folder").addEventListener("click", openDetailFolder);
    $("#btn-delete-one").addEventListener("click", deleteFromDetail);
    document.querySelectorAll(".modal").forEach(function (m) {
      m.addEventListener("click", function (e) {
        if (e.target === m || e.target.closest("[data-close]")) closeModal(m);
      });
      m.addEventListener("keydown", function (e) { if (e.key === "Tab") trapFocus(m, e); });
    });
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      var open = document.querySelector(".modal:not([hidden])");
      if (open) closeModal(open);
      $("#history-menu").hidden = true;
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    bind();
    loadConfigState().then(loadUsers).then(refreshAll);
  });
})();
