"""Flask 应用工厂与 HTTP 路由。"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.exceptions import HTTPException

from . import dialogs, paths, repkg, steam, wallpapers
from .config import ConfigError, ConfigStore, normalize_repkg
from .history import HistoryStore
from .service import WallpaperService, open_in_file_manager, parse_int
from .steam import SubscriptionCache

log = logging.getLogger(__name__)


def _ok(data: Any = None, **extra):
    body = {"success": True}
    if data is not None:
        body["data"] = data
    body.update(extra)
    return jsonify(body)


def _fail(error: str, status: int):
    return jsonify({"success": False, "error": error}), status


def create_app(
    config: dict[str, Any] | None = None,
    data_dir: str | Path | None = None,
    extractor: repkg.ExtractManager | None = None,
) -> Flask:
    """创建应用。

    config:    运行期覆盖的配置键(仅白名单键有效,不会写入文件),便于测试注入。
    data_dir:  配置与搜索历史所在目录;省略时按运行环境取默认数据目录。
    extractor: 解包任务管理器;省略时使用随程序分发的 RePKG.exe,测试可注入假实现。
    """
    res = paths.resource_dir()
    app = Flask(
        "wpmanager",
        template_folder=str(res / "templates"),
        static_folder=str(res / "static"),
    )
    data = paths.prepare_data_dir(Path(data_dir) if data_dir is not None else None)
    store = ConfigStore(paths.config_path(data), overrides=config)
    service = WallpaperService(store, SubscriptionCache())
    history = HistoryStore(paths.history_path(data))
    app.extensions["wp_config"] = store
    app.extensions["wp_service"] = service
    extractor = extractor or repkg.ExtractManager()
    app.extensions["wp_extract"] = extractor
    app.extensions["wp_history"] = history
    app.extensions["wp_data_dir"] = data

    # ------------------------------------------------------------ 页面
    @app.get("/")
    def home():
        return render_template("index.html", theme=store.snapshot()["theme"])

    # ------------------------------------------------------------ 壁纸
    @app.get("/api/wallpapers")
    def list_wallpapers():
        return _ok(service.list_wallpapers(request.args))

    @app.get("/api/wallpapers/<wid>")
    def wallpaper_details(wid: str):
        item = service.details(wid)
        if item is None:
            return _fail("Wallpaper not found", 404)
        return _ok(item)

    @app.get("/api/wallpapers/<wid>/preview")
    def wallpaper_preview(wid: str):
        file = service.preview_file(wid)
        if file is None:
            return _fail("Preview not available", 404)
        mimetype = wallpapers.PREVIEW_MIMETYPES.get(file.suffix[1:].lower(), "application/octet-stream")
        try:
            return send_file(file, mimetype=mimetype, conditional=True)
        except OSError:
            return _fail("Preview not available", 404)

    @app.get("/api/wallpapers/<wid>/media")
    def wallpaper_media(wid: str):
        file = service.media_file(wid)
        if file is None:
            return _fail("Media not available", 404)
        mimetype = wallpapers.VIDEO_MIMETYPES.get(file.suffix[1:].lower(), "application/octet-stream")
        try:
            return send_file(file, mimetype=mimetype, conditional=True)
        except OSError:
            return _fail("Media not available", 404)

    # 用 path 转换器接住含分隔符的“ID”,让它们统一走校验并以失败形式返回
    @app.delete("/api/wallpapers/<path:wid>")
    def remove_wallpaper(wid: str):
        if service.delete(wid):
            return jsonify({"success": True, "message": "Wallpaper deleted successfully"})
        return jsonify({"success": False, "message": "Failed to delete wallpaper"})

    @app.post("/api/wallpapers/<wid>/open-folder")
    def open_folder(wid: str):
        if service.open_folder(wid):
            return jsonify({"success": True, "message": "Folder opened successfully"})
        return jsonify({"success": False, "message": "Failed to open folder"})

    # ------------------------------------------------------------ 解包(RePKG)
    @app.post("/api/extract")
    def start_extract():
        payload = request.get_json(silent=True)
        payload = payload if isinstance(payload, dict) else {}
        try:
            opts = store.snapshot()["repkg"]
            if "options" in payload:
                opts = {**opts, **normalize_repkg(payload["options"])}
            items = service.extract_items(payload.get("ids"))
            job = extractor.start(items, opts)
        except (ConfigError, repkg.RepkgError) as exc:
            return _fail(str(exc), getattr(exc, "status", 400))
        return _ok(job)

    @app.get("/api/extract/<job_id>")
    def extract_status(job_id: str):
        since = request.args.get("since", "0")
        try:
            return _ok(extractor.snapshot(job_id, parse_int(since, 0)))
        except repkg.RepkgError as exc:
            return _fail(str(exc), exc.status)

    @app.delete("/api/extract/<job_id>")
    def extract_cancel(job_id: str):
        try:
            return _ok(extractor.cancel(job_id))
        except repkg.RepkgError as exc:
            return _fail(str(exc), exc.status)

    @app.post("/api/extract/<job_id>/open-output")
    def extract_open_output(job_id: str):
        try:
            folder = extractor.item_dir(job_id)
        except repkg.RepkgError as exc:
            return _fail(str(exc), exc.status)
        if folder.is_dir() and open_in_file_manager(str(folder)):
            return jsonify({"success": True, "message": "Folder opened successfully"})
        return jsonify({"success": False, "message": "Failed to open folder"})

    # ------------------------------------------------------------ 用户/统计/路径
    @app.get("/api/users")
    def users():
        return _ok(service.list_users())

    @app.get("/api/stats")
    def stats():
        return _ok(service.stats(request.args.get("user") or "all"))

    @app.get("/api/steam-paths")
    def steam_paths():
        return _ok(service.steam_paths())

    # ------------------------------------------------------------ 路径检测/选择
    @app.get("/api/detect-paths")
    def detect_paths():
        userdata = steam.auto_detect_userdata()
        return _ok(
            {
                "content_dirs": [str(p) for p in steam.detect_content_dirs()],
                "userdata": str(userdata) if userdata else None,
            }
        )

    @app.post("/api/browse-directory")
    def browse_directory():
        payload = request.get_json(silent=True)
        payload = payload if isinstance(payload, dict) else {}
        kind = payload.get("kind")
        if kind not in ("content", "userdata"):
            return _fail("kind 必须是 content 或 userdata", 400)
        initial = payload.get("initial")
        initial = initial if isinstance(initial, str) else ""
        title = (
            "选择 Steam 创意工坊内容目录(…/workshop/content/431960,也可选择 Steam 或库根目录)"
            if kind == "content"
            else "选择 Steam 的 userdata 目录(也可选择 Steam 根目录)"
        )
        try:
            chosen = dialogs.pick_directory(initial, title)
        except dialogs.DialogUnavailable as exc:
            return _fail(str(exc), 500)
        if chosen is None:
            return _ok({"path": None, "cancelled": True})
        resolved = (steam.resolve_content_dir if kind == "content" else steam.resolve_userdata_dir)(chosen)
        return _ok({"path": str(resolved if resolved else chosen), "cancelled": False, "resolved": resolved is not None})

    # ------------------------------------------------------------ 配置
    @app.get("/api/config")
    def read_config():
        return _ok(store.snapshot())

    @app.post("/api/config")
    def save_config():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not payload:
            return _fail("请求数据为空", 400)
        try:
            store.update(payload)
        except ConfigError as exc:
            return _fail(str(exc), 400)
        except OSError as exc:
            log.exception("保存配置失败")
            return _fail(f"保存配置失败: {exc}", 500)
        service.reset_subscription_cache()
        return jsonify({"success": True, "message": "配置保存成功"})

    # ------------------------------------------------------------ 搜索历史
    @app.get("/api/search-history")
    def get_history():
        return _ok(history.list())

    @app.post("/api/search-history")
    def add_history():
        payload = request.get_json(silent=True)
        keyword = payload.get("keyword") if isinstance(payload, dict) else None
        if not isinstance(keyword, str) or not keyword.strip():
            return _fail("搜索关键词不能为空", 400)
        try:
            return _ok(history.add(keyword))
        except OSError as exc:
            log.exception("写入搜索历史失败")
            return _fail(f"保存搜索历史失败: {exc}", 500)

    @app.delete("/api/search-history")
    def clear_history():
        try:
            return _ok(history.clear())
        except OSError as exc:
            log.exception("清空搜索历史失败")
            return _fail(f"清空搜索历史失败: {exc}", 500)

    # ------------------------------------------------------------ 错误
    @app.errorhandler(Exception)
    def on_error(exc: Exception):
        if isinstance(exc, HTTPException):
            if request.path.startswith("/api/"):
                return _fail(exc.description or exc.name, exc.code or 500)
            return exc
        log.exception("未处理的异常")
        if request.path.startswith("/api/"):
            return _fail("Internal server error", 500)
        return "Internal server error", 500

    return app
