/* CSV 导出:格式见规格 3.3。纯函数,浏览器与 Node(测试)共用。 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.WPExport = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  var BOM = "\ufeff";
  var HEADER = "ID,标题,类型,年龄分级,大小,状态,路径";
  var MIME = "text/csv;charset=utf-8;";

  function quote(value) {
    return '"' + String(value).replace(/"/g, '""') + '"';
  }

  // 行分隔符 \n,最后一行后没有换行符;不含 BOM(BOM 在生成 Blob 时加)
  function buildCsv(items) {
    var lines = [HEADER];
    items.forEach(function (it) {
      lines.push(
        [
          it.id,
          quote(it.title),
          it.type_label,
          it.content_rating_label,
          it.size_formatted,
          it.subscribed ? "已订阅" : "未订阅",
          quote(it.path),
        ].join(",")
      );
    });
    return lines.join("\n");
  }

  function pad(n) {
    return (n < 10 ? "0" : "") + n;
  }

  // kind: "subscribed" | "unsubscribed";日期取本地当天
  function filename(kind, date) {
    var d = date || new Date();
    var day = d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
    return "wallpapers_" + kind + "_" + day + ".csv";
  }

  // 导出请求:取全部结果(page_size=0),只带 search 与 user,不带类型/年龄分级筛选
  function buildExportQuery(search, user) {
    var p = new URLSearchParams();
    p.set("subscribed_page", "1");
    p.set("unsubscribed_page", "1");
    p.set("page_size", "0");
    if (search) p.set("search", search);
    if (user && user !== "all") p.set("user", user);
    return p.toString();
  }

  return {
    BOM: BOM,
    HEADER: HEADER,
    MIME: MIME,
    buildCsv: buildCsv,
    buildExportQuery: buildExportQuery,
    filename: filename,
  };
});
