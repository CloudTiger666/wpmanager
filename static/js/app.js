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
    return !!(state.search || $("#type-select").value || $("#rating-select").value);
  }

  function clearFilters() {
    state.search = "";
    $("#search-input").value = "";
    $("#type-select").value = "";
    $("#rating-select").value = "";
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
    if (kind === "unsubscribed") {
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
            if (res.success) { ok++; state.selected.delete(id); }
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
      prev.appendChild(
        !previewsVisible()
          ? h("span", { class: "nopreview", text: "预览已隐藏" })
          : w.preview_available
          ? h("img", { src: "/api/wallpapers/" + w.id + "/preview", alt: w.title })
          : h("span", { class: "nopreview", text: "无预览" })
      );
      var list = $("#detail-list");
      list.innerHTML = "";
      function row(label, value) {
        list.appendChild(h("dt", { text: label }));
        list.appendChild(h("dd", {}, [typeof value === "string" ? document.createTextNode(value) : value]));
      }
      $("#detail-title").textContent = w.title;
      row("ID", w.id);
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
    $("#btn-search").addEventListener("click", doSearch);
    $("#search-input").addEventListener("keydown", function (e) { if (e.key === "Enter") doSearch(); });
    $("#btn-history").addEventListener("click", toggleHistory);
    document.addEventListener("click", function (e) {
      if (!e.target.closest(".search-box")) $("#history-menu").hidden = true;
    });
    ["#user-select", "#type-select", "#rating-select"].forEach(function (sel) {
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
