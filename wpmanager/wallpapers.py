"""壁纸目录的磁盘层:扫描、元数据、大小、预览图查找、安全删除。"""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ID_RE = re.compile(r"[0-9]+")

TYPE_LABELS = {"scene": "场景", "video": "视频", "web": "网页"}
RATING_LABELS = {"Everyone": "大众级", "Questionable": "家长指导级", "Mature": "成人级(R-18)"}
UNKNOWN_TYPE_LABEL = "未知"
UNRATED_LABEL = "未分级"
# 解包结果放在壁纸目录下的这个子目录。预览图查找跳过它,避免把解出的贴图当成预览图。
EXTRACT_DIR_NAME = "extracted"

# 标准名(preview.*)与回退扫描使用不同的扩展名优先级,这是规格要求
STANDARD_PREVIEW_EXTS = ("jpg", "jpeg", "png", "gif", "webp", "bmp", "tga")
FALLBACK_PREVIEW_EXTS = ("jpg", "jpeg", "png", "gif", "bmp", "webp", "tga")
FALLBACK_MAX_BYTES = 50 * 1024 * 1024  # 含

PREVIEW_MIMETYPES = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "bmp": "image/bmp",
    "webp": "image/webp",
    "tga": "image/x-tga",
}

VIDEO_EXTS = ("mp4", "webm", "mkv", "mov")
VIDEO_MIMETYPES = {
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mkv": "video/x-matroska",
    "mov": "video/quicktime",
}


def is_valid_id(wid: Any) -> bool:
    return isinstance(wid, str) and _ID_RE.fullmatch(wid) is not None


_SIZE_UNITS = ("B", "KB", "MB", "GB", "TB", "PB")


def format_size(num_bytes: int) -> str:
    """以 1024 为进制、保留 1 位小数的大小文本。"""
    value = max(int(num_bytes), 0)
    level = 0
    while level < len(_SIZE_UNITS) - 1 and value >= 1024 ** (level + 1):
        level += 1
    return f"{value / 1024 ** level:.1f} {_SIZE_UNITS[level]}"


def type_label(wtype: str | None) -> str:
    return TYPE_LABELS.get(wtype, UNKNOWN_TYPE_LABEL) if wtype is not None else UNKNOWN_TYPE_LABEL


def rating_label(rating: str | None) -> str:
    return RATING_LABELS.get(rating, UNRATED_LABEL) if rating is not None else UNRATED_LABEL


# 创意工坊标签里的分级。与 project.json 的 contentrating 用同一套三个值。
_RATING_TAGS = frozenset(RATING_LABELS)
_STEAM_PAGE = re.compile(r"steam://url/CommunityFilePage/[0-9]+")


def rating_in_tags(tags: str) -> str | None:
    """从逗号分隔的工坊标签里取出分级。多个分级时用最后一个。"""
    found = None
    for part in tags.split(","):
        part = part.strip()
        if part in _RATING_TAGS:
            found = part
    return found


def steam_page_url(raw: str | None, wid: str) -> str | None:
    """优先用缓存里的工坊链接。没有合法链接时，用数字 ID 拼出 Steam 社区页。"""
    if isinstance(raw, str) and _STEAM_PAGE.fullmatch(raw):
        return raw
    if wid.isdigit():
        return f"steam://url/CommunityFilePage/{wid}"
    return None


@dataclass(frozen=True)
class WorkshopEntry:
    workshop_id: str
    title: str | None = None
    type: str | None = None  # 已转小写
    content_rating: str | None = None
    workshop_url: str | None = None
    favorite: bool = False
    filesize: int | None = None


def read_workshop_entries(path: Path) -> dict[str, WorkshopEntry]:
    """读取壁纸引擎 workshopcache.json，按 workshopid 索引。

    文件缺失或损坏时返回空字典。调用方再退回 project.json 和目录大小。
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return {}
    items = data.get("wallpapers") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return {}
    entries: dict[str, WorkshopEntry] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        wid = item.get("workshopid")
        if isinstance(wid, int) and not isinstance(wid, bool):
            wid = str(wid)
        if not isinstance(wid, str) or not wid.isdigit():
            continue
        tags = item.get("tags")
        title = item.get("title")
        wtype = item.get("type")
        filesize = item.get("filesize")
        url = item.get("workshopurl")
        entries[wid] = WorkshopEntry(
            workshop_id=wid,
            title=title if isinstance(title, str) and title != "" else None,
            type=wtype.lower() if isinstance(wtype, str) else None,
            content_rating=rating_in_tags(tags) if isinstance(tags, str) else None,
            workshop_url=url if isinstance(url, str) and _STEAM_PAGE.fullmatch(url) else None,
            favorite=item.get("favorite") is True,
            filesize=filesize if isinstance(filesize, int) and not isinstance(filesize, bool) and filesize >= 0 else None,
        )
    return entries


@dataclass
class ProjectMeta:
    title: str | None = None  # None 表示缺失
    type: str | None = None  # 已转小写
    content_rating: str | None = None  # 原样
    file: str | None = None  # project.json 的相对媒体路径


def read_project(folder: Path) -> ProjectMeta:
    """读取 project.json。文件缺失、语法错误、带 BOM、顶层非对象,或字段类型不对时按缺失处理。"""
    try:
        raw = (Path(folder) / "project.json").read_bytes()
    except OSError:
        return ProjectMeta()
    if raw.startswith(b"\xef\xbb\xbf"):
        return ProjectMeta()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return ProjectMeta()
    if not isinstance(data, dict):
        return ProjectMeta()
    title = data.get("title")
    wtype = data.get("type")
    rating = data.get("contentrating")
    media = data.get("file")
    return ProjectMeta(
        title=title if isinstance(title, str) else None,
        type=wtype.lower() if isinstance(wtype, str) else None,
        content_rating=rating if isinstance(rating, str) else None,
        file=media if isinstance(media, str) and media else None,
    )


def folder_size(folder: Path) -> int:
    """目录内所有普通文件(含子目录)的字节数之和。符号链接不计入,也不进入链接指向的目录。"""
    # Windows 上 DirEntry.stat() 直接取自目录枚举结果,省掉逐个文件的 lstat 系统调用
    total = 0
    stack = [os.fspath(folder)]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _ext(name: str) -> str:
    return os.path.splitext(name)[1][1:].lower()


def find_preview(folder: Path) -> Path | None:
    """按规格 5.2 的两步规则挑选预览图;不处理图像内容。"""
    folder = Path(folder)
    # 第 1 步:顶层的标准名 preview.<ext>,不限大小
    try:
        top = [e for e in os.scandir(folder) if e.is_file()]
    except OSError:
        return None
    best: tuple[int, str, str] | None = None
    for entry in top:
        stem, ext = os.path.splitext(entry.name)
        ext = ext[1:].lower()
        if stem.lower() == "preview" and ext in STANDARD_PREVIEW_EXTS:
            key = (STANDARD_PREVIEW_EXTS.index(ext), entry.name.lower(), entry.name)
            if best is None or key < best:
                best = key
    if best is not None:
        return folder / best[2]

    # 第 2 步:递归扫描,扩展名优先级不同,且排除 >50MiB 的文件
    candidates: list[tuple[int, int, tuple[str, ...], str, str]] = []
    for dirpath, dirnames, files in os.walk(folder):
        if os.path.normcase(dirpath) == os.path.normcase(os.fspath(folder)):
            dirnames[:] = [d for d in dirnames if d.lower() != EXTRACT_DIR_NAME]
        rel = os.path.relpath(dirpath, folder)
        parts = () if rel == "." else tuple(p.lower() for p in Path(rel).parts)
        for name in files:
            ext = _ext(name)
            if ext not in FALLBACK_PREVIEW_EXTS:
                continue
            full = os.path.join(dirpath, name)
            try:
                if os.path.getsize(full) > FALLBACK_MAX_BYTES:
                    continue
            except OSError:
                continue
            candidates.append(
                (FALLBACK_PREVIEW_EXTS.index(ext), len(parts), parts, name.lower(), full)
            )
    if not candidates:
        return None
    return Path(min(candidates)[4])


def _safe_under(folder: Path, rel: str) -> Path | None:
    """把相对路径解析到 folder 下;穿越或不存在则 None。"""
    try:
        root = folder.resolve()
        target = (folder / rel).resolve()
        target.relative_to(root)
    except (OSError, ValueError):
        return None
    return target


def find_video(folder: Path, meta: ProjectMeta | None = None) -> Path | None:
    """定位壁纸目录内的视频文件。优先 project.json 的 file,否则顶层按扩展名扫。"""
    folder = Path(folder)
    if meta is None:
        meta = read_project(folder)
    if meta.file:
        target = _safe_under(folder, meta.file)
        if target is not None and target.is_file() and _ext(target.name) in VIDEO_EXTS:
            return target
    try:
        top = [e for e in os.scandir(folder) if e.is_file(follow_symlinks=False)]
    except OSError:
        return None
    best: tuple[int, str, str] | None = None
    for entry in top:
        ext = _ext(entry.name)
        if ext not in VIDEO_EXTS:
            continue
        key = (VIDEO_EXTS.index(ext), entry.name.lower(), entry.name)
        if best is None or key < best:
            best = key
    return folder / best[2] if best is not None else None


def _stamp(path: str, with_size: bool = False):
    try:
        info = os.stat(path)
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size) if with_size else info.st_mtime_ns


class DiskCache:
    """按修改时间缓存每个壁纸目录的大小、project.json 解析结果与预览图位置。

    大小与预览图以壁纸目录本身的 mtime 为准:顶层文件的增删、替换会让缓存失效,
    但只改动子目录里的文件不会。project.json 以它自己的 mtime 与大小为准。
    """

    def __init__(self):
        self._sizes: dict[str, tuple[int, int]] = {}
        self._metas: dict[str, tuple[tuple[int, int], ProjectMeta]] = {}
        self._previews: dict[str, tuple[int, Path | None]] = {}

    @staticmethod
    def _get(store: dict, key: str, stamp, compute):
        if stamp is None:
            return compute()
        hit = store.get(key)
        if hit is not None and hit[0] == stamp:
            return hit[1]
        value = compute()
        store[key] = (stamp, value)
        return value

    def size(self, folder: Path) -> int:
        key = os.fspath(folder)
        return self._get(self._sizes, key, _stamp(key), lambda: folder_size(folder))

    def meta(self, folder: Path) -> ProjectMeta:
        key = os.path.join(folder, "project.json")
        return self._get(self._metas, key, _stamp(key, with_size=True), lambda: read_project(folder))

    def preview(self, folder: Path) -> Path | None:
        key = os.fspath(folder)
        return self._get(self._previews, key, _stamp(key), lambda: find_preview(folder))


class WallpaperDisk:
    """内容目录上的只读/删除操作。所有结果都来自实时扫描,不做缓存。"""

    def __init__(self, content_dir: Path | None):
        self.content_dir = Path(content_dir) if content_dir else None

    def list_ids(self) -> list[str]:
        if self.content_dir is None:
            return []
        try:
            with os.scandir(self.content_dir) as it:
                return [
                    e.name
                    for e in it
                    if _ID_RE.fullmatch(e.name) and e.is_dir()
                ]
        except OSError:
            return []

    def folder_for(self, wid: str) -> Path | None:
        """返回壁纸目录;ID 非法或目录不存在时返回 None。"""
        if self.content_dir is None or not is_valid_id(wid):
            return None
        folder = self.content_dir / wid
        return folder if folder.is_dir() else None

    def delete(self, wid: str) -> bool:
        """仅删除内容目录的直接子目录。任何可疑输入都当作失败,绝不触碰目录之外的内容。"""
        try:
            if self.content_dir is None or not is_valid_id(wid):
                return False
            real_content = os.path.realpath(self.content_dir)
            target = os.path.join(real_content, wid)
            if os.path.islink(target):
                return False
            real_target = os.path.realpath(target)
            if os.path.normcase(os.path.dirname(real_target)) != os.path.normcase(real_content):
                return False
            if os.path.basename(real_target) != wid or not os.path.isdir(real_target):
                return False
            shutil.rmtree(real_target)
            return not os.path.exists(real_target)
        except Exception:
            return False
