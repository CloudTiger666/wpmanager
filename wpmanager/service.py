"""业务层:把配置、订阅数据与磁盘壁纸组合成列表/统计/详情。"""
from __future__ import annotations

import logging
import math
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import repkg, steam, wallpapers
from .config import ConfigStore
from .wallpapers import WallpaperDisk

log = logging.getLogger(__name__)

PAGE_SIZES = (10, 20, 50)
DEFAULT_PAGE_SIZE = 20

# 扫描目录是 I/O 密集型,多线程可并行等待磁盘
_POOL = ThreadPoolExecutor(max_workers=8)


def parse_int(value: Any, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def normalize_page_size(raw: Any) -> int:
    if raw is None:
        return DEFAULT_PAGE_SIZE
    size = parse_int(raw, DEFAULT_PAGE_SIZE)
    if size == 0 or size in PAGE_SIZES:
        return size
    return DEFAULT_PAGE_SIZE


def normalize_page(raw: Any) -> int:
    page = parse_int(raw, 1) if raw is not None else 1
    return page if page > 0 else 1


def open_in_file_manager(path: str) -> bool:
    """在系统文件管理器中打开目录。explorer 的退出码不可靠,只要能启动就算成功。"""
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False


class WallpaperService:
    def __init__(self, config: ConfigStore, cache: steam.SubscriptionCache | None = None):
        self.config = config
        self.cache = cache or steam.SubscriptionCache()
        self.disk_cache = wallpapers.DiskCache()
        self._workshop_cache: tuple | None = None

    # ------------------------------------------------------------ 路径
    def content_dir(self) -> Path | None:
        """content_path 覆盖 steam_library_path;两者都为空时没有内容目录。"""
        value = self.config.get_str("content_path") or self.config.get_str("steam_library_path")
        return Path(value) if value else None

    def content_path_text(self) -> str:
        d = self.content_dir()
        return str(d) if d else "."

    def manifest_path(self) -> Path | None:
        override = self.config.get_str("workshop_file")
        if override:
            return Path(override)
        content = self.content_dir()
        if content is None:
            return None
        return content.parent.parent / steam.MANIFEST_FILE

    def steam_paths(self) -> dict[str, Any]:
        res = steam.resolve_userdata(self.config.get_str("steam_userdata_path"))
        return {
            "configured_userdata_path": res.configured,
            "actual_userdata_path": str(res.actual) if res.actual else None,
            "content_path": self.content_path_text(),
            "using_fallback": res.using_fallback,
        }

    def _users(self) -> list[steam.UserSubscriptions]:
        res = steam.resolve_userdata(self.config.get_str("steam_userdata_path"))
        return self.cache.users_for(res.actual)

    def reset_subscription_cache(self) -> None:
        self.cache.invalidate()

    def disk(self) -> WallpaperDisk:
        return WallpaperDisk(self.content_dir())

    def _workshop(self) -> dict[str, wallpapers.WorkshopEntry]:
        """创意工坊缓存。文件按 mtime 与大小失效；没有文件时退回空表。"""
        content = self.content_dir()
        if content is None:
            return {}
        # 内容目录是 .../steamapps/workshop/content/431960，缓存与它同库。
        path = content.parent.parent.parent / "common" / "wallpaper_engine" / "bin" / "workshopcache.json"
        try:
            info = path.stat()
        except OSError:
            return {}
        key = (os.fspath(path), info.st_mtime_ns, info.st_size)
        hit = self._workshop_cache
        if hit is not None and hit[0] == key:
            return hit[1]
        entries = wallpapers.read_workshop_entries(path)
        self._workshop_cache = (key, entries)
        return entries

    def _entry(self, wid: str) -> wallpapers.WorkshopEntry | None:
        return self._workshop().get(wid)

    def _content_rating(self, wid: str, meta: wallpapers.ProjectMeta) -> str | None:
        """工坊缓存里的分级优先；没有这条缓存时用 project.json。"""
        entry = self._entry(wid)
        if entry is not None and entry.content_rating is not None:
            return entry.content_rating
        return meta.content_rating

    def _type(self, wid: str, meta: wallpapers.ProjectMeta) -> str | None:
        """工坊缓存里的 type 优先；没有这条缓存或字段缺失时用 project.json。"""
        entry = self._entry(wid)
        if entry is not None and entry.type is not None:
            return entry.type
        return meta.type

    def _title(self, wid: str, meta: wallpapers.ProjectMeta) -> str:
        """工坊缓存标题优先。缓存没有标题时用 project.json，再没有则用 ID。"""
        entry = self._entry(wid)
        if entry is not None and entry.title:
            return entry.title
        if meta.title is not None:
            return meta.title
        return f"ID: {self._public_id(wid)}"

    def _public_id(self, wid: str) -> str:
        """缓存里的 workshopid 优先。没有这条缓存时用目录名。"""
        entry = self._entry(wid)
        return entry.workshop_id if entry is not None else wid

    def _bytes(self, wid: str, folder: Path) -> int:
        """缓存里有 filesize 就用它，没有再按目录里的真实文件计算。"""
        entry = self._entry(wid)
        if entry is not None and entry.filesize is not None:
            return entry.filesize
        return self.disk_cache.size(folder)

    def _sizes(self, folders: dict[str, Path]) -> dict[str, int]:
        sizes: dict[str, int] = {}
        missing: dict[str, Path] = {}
        for wid, folder in folders.items():
            entry = self._entry(wid)
            if entry is not None and entry.filesize is not None:
                sizes[wid] = entry.filesize
            else:
                missing[wid] = folder
        if missing:
            sizes.update(self._map(self.disk_cache.size, missing))
        return sizes

    # ------------------------------------------------------------ 订阅视图
    @staticmethod
    def split_by_view(
        ids: list[str], users: list[steam.UserSubscriptions], user: str | None
    ) -> tuple[set[str], set[str]]:
        """返回 (已订阅集合, 未订阅集合)。user 为 None/'all' 时取所有用户活跃订阅的并集。"""
        on_disk = set(ids)
        if user in (None, "all"):
            active: set[str] = set()
            for u in users:
                active |= u.active_ids()
        else:
            match = next((u for u in users if u.user_id == user), None)
            if match is None:  # 不存在的用户(或没有订阅文件):两栏都为空
                return set(), set()
            active = match.active_ids()
        subscribed = active & on_disk
        return subscribed, on_disk - subscribed

    @staticmethod
    def _user_counts(wid: str, users: list[steam.UserSubscriptions]) -> tuple[int, int]:
        total = sum(1 for u in users if wid in u.entries)
        active = sum(1 for u in users if wid in u.entries and u.entries[wid].active)
        return active, total

    # ------------------------------------------------------------ 条目构造
    def _item(
        self,
        wid: str,
        folder: Path,
        subscribed: bool,
        users: list[steam.UserSubscriptions],
        meta: wallpapers.ProjectMeta | None = None,
        size: int | None = None,
    ) -> dict[str, Any]:
        meta = meta or self.disk_cache.meta(folder)
        entry = self._entry(wid)
        size = self._bytes(wid, folder) if size is None else size
        preview = self.disk_cache.preview(folder)
        by_users, total_users = self._user_counts(wid, users)
        rating = self._content_rating(wid, meta)
        wtype = self._type(wid, meta)
        public_id = self._public_id(wid)
        return {
            "id": public_id,
            "title": self._title(wid, meta),
            "type": wtype,
            "type_label": wallpapers.type_label(wtype),
            "content_rating": rating,
            "content_rating_label": wallpapers.rating_label(rating),
            "favorite": bool(entry and entry.favorite),
            "workshop_url": wallpapers.steam_page_url(entry.workshop_url if entry else None, public_id),
            "size": size,
            "size_formatted": wallpapers.format_size(size),
            "path": os.path.abspath(folder),
            "preview_available": preview is not None,
            "preview_type": None
            if preview is None
            else ("gif" if preview.suffix.lower() == ".gif" else "image"),
            "subscribed": subscribed,
            "subscribed_by_users": by_users,
            "total_users": total_users,
        }

    @staticmethod
    def _map(fn, folders: dict[str, Path]) -> dict[str, Any]:
        return dict(zip(folders, _POOL.map(fn, folders.values())))

    # ------------------------------------------------------------ 列表
    def list_wallpapers(self, args) -> dict[str, Any]:
        user = args.get("user") or "all"
        search = (args.get("search") or "").strip().lower()
        wtype = args.get("wallpaper_type") or ""
        rating = args.get("content_rating") or ""
        only_favorite = args.get("favorite") == "1"
        page_size = normalize_page_size(args.get("page_size"))
        legacy_page = args.get("page")
        sub_page = normalize_page(args.get("subscribed_page", legacy_page))
        unsub_page = normalize_page(args.get("unsubscribed_page", legacy_page))

        disk = self.disk()
        users = self._users()
        ids = disk.list_ids()
        subscribed_ids, unsubscribed_ids = self.split_by_view(ids, users, user)

        folders = {wid: disk.content_dir / wid for wid in subscribed_ids | unsubscribed_ids}
        sizes = self._sizes(folders)
        need_meta = bool(search or wtype or rating)
        metas = self._map(self.disk_cache.meta, folders) if need_meta else {}

        def passes_filters(wid: str) -> bool:
            if need_meta:
                meta = metas[wid]
                if search and search not in self._title(wid, meta).lower():
                    return False
                if wtype:
                    current_type = self._type(wid, meta)
                    if wtype == "none":
                        if current_type is not None:
                            return False
                    elif current_type != wtype:
                        return False
                if rating:
                    current = self._content_rating(wid, meta)
                    if rating == "none":
                        if current is not None:
                            return False
                    elif current != rating:
                        return False
            if only_favorite:
                entry = self._entry(wid)
                if entry is None or not entry.favorite:
                    return False
            return True

        def column(id_set: set[str], page: int, is_subscribed: bool) -> dict[str, Any]:
            selected = [wid for wid in id_set if passes_filters(wid)]
            selected.sort(key=lambda w: (-sizes[w], int(w)))
            total = len(selected)
            if page_size == 0:
                page, total_pages, chunk = 1, 1, selected
            else:
                total_pages = max(1, math.ceil(total / page_size))
                page = min(page, total_pages)
                chunk = selected[(page - 1) * page_size : page * page_size]
            items = list(
                _POOL.map(
                    lambda wid: self._item(wid, folders[wid], is_subscribed, users, metas.get(wid), sizes[wid]),
                    chunk,
                )
            )
            return {
                "total": total,
                "page": page,
                "page_size": page_size,
                "total_pages": total_pages,
                "wallpapers": items,
            }

        return {
            "subscribed": column(subscribed_ids, sub_page, True),
            "unsubscribed": column(unsubscribed_ids, unsub_page, False),
        }

    # ------------------------------------------------------------ 统计
    def stats(self, user: str | None) -> dict[str, Any]:
        disk = self.disk()
        ids = disk.list_ids()
        subscribed_ids, unsubscribed_ids = self.split_by_view(ids, self._users(), user or "all")
        sizes = self._sizes({w: disk.content_dir / w for w in subscribed_ids | unsubscribed_ids})

        def bucket(id_set: set[str]) -> dict[str, Any]:
            size = sum(sizes[w] for w in id_set)
            return {"count": len(id_set), "size": size, "size_formatted": wallpapers.format_size(size)}

        total_ids = subscribed_ids | unsubscribed_ids
        return {
            "total": bucket(total_ids),
            "subscribed": bucket(subscribed_ids),
            "unsubscribed": bucket(unsubscribed_ids),
        }

    # ------------------------------------------------------------ 用户
    def list_users(self) -> list[dict[str, Any]]:
        on_disk = set(self.disk().list_ids())
        return [
            {
                "id": u.user_id,
                "display_name": f"用户 {u.user_id}",
                "subscription_count": len(u.active_ids() & on_disk),
            }
            for u in self._users()
        ]

    # ------------------------------------------------------------ 详情
    def details(self, wid: str) -> dict[str, Any] | None:
        folder = self.disk().folder_for(wid)
        if folder is None:
            return None
        users = self._users()
        if users:
            subscribed = any(u.entries[wid].active for u in users if wid in u.entries)
        else:  # 完全没有订阅文件时才回退到已安装清单
            subscribed = wid in steam.parse_installed_manifest(self.manifest_path())
        item = self._item(wid, folder, subscribed, users)
        item["subscription_details"] = [
            {
                "user_id": u.user_id,
                "time_subscribed": u.entries[wid].time_subscribed,
                "disabled_locally": u.entries[wid].disabled_locally,
                "is_active": u.entries[wid].active,
            }
            for u in users
            if wid in u.entries
        ]
        item["confidence"] = "high"
        item["media_available"] = self.media_file(wid) is not None
        return item

    # ------------------------------------------------------------ 预览
    def preview_file(self, wid: str) -> Path | None:
        folder = self.disk().folder_for(wid)
        return self.disk_cache.preview(folder) if folder else None

    def media_file(self, wid: str) -> Path | None:
        folder = self.disk().folder_for(wid)
        if folder is None:
            return None
        return wallpapers.find_video(folder, self.disk_cache.meta(folder))

    # ------------------------------------------------------------ 解包
    def extract_items(self, ids: Any) -> list[repkg.ExtractItem]:
        """把请求里的壁纸 ID 解析成解包条目。路径只由内容目录和 ID 拼出,不接受前端传来的路径。

        只允许场景类型;没有 scene.pkg 的壁纸照常返回(pkg 为 None),由任务把它标为跳过。
        """
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise repkg.RepkgError("ids 必须是非空的壁纸 ID 列表")
        ids = list(dict.fromkeys(ids))
        if len(ids) > repkg.MAX_IDS:
            raise repkg.RepkgError(f"一次最多解包 {repkg.MAX_IDS} 个壁纸")
        disk = self.disk()
        items = []
        for wid in ids:
            folder = disk.folder_for(wid)
            if folder is None:
                raise repkg.RepkgError(f"壁纸 {wid} 不存在")
            meta = self.disk_cache.meta(folder)
            if self._type(wid, meta) != "scene":
                raise repkg.RepkgError(f"壁纸 {wid} 不是场景类型,只有场景壁纸可以解包")
            pkg = folder / repkg.PKG_NAME
            items.append(repkg.ExtractItem(
                wid, meta.title, pkg if pkg.is_file() else None, folder / repkg.EXTRACT_DIR_NAME
            ))
        return items

    # ------------------------------------------------------------ 删除/打开
    def delete(self, wid: str) -> bool:
        return self.disk().delete(wid)

    def open_folder(self, wid: str) -> bool:
        folder = self.disk().folder_for(wid)
        if folder is None:
            return False
        return open_in_file_manager(str(folder))
