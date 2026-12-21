"""Steam 相关的本地文件解析:userdata 目录解析、订阅文件、已安装清单。"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import vdf

log = logging.getLogger(__name__)

WORKSHOP_APP_ID = "431960"
SUBSCRIPTION_FILE = f"{WORKSHOP_APP_ID}_subscriptions.vdf"
MANIFEST_FILE = f"appworkshop_{WORKSHOP_APP_ID}.acf"
CACHE_TTL_SECONDS = 30.0


# ----------------------------------------------------------------- userdata
def candidate_steam_roots() -> list[Path]:
    """自动检测用的 Steam 安装根目录候选(注册表优先,其后是常见安装位置)。"""
    roots: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"
            ) as key:
                install_path, _ = winreg.QueryValueEx(key, "InstallPath")
            if install_path:
                roots.append(Path(install_path))
        except OSError:
            pass
        for env in ("ProgramFiles(x86)", "ProgramFiles"):
            base = os.environ.get(env)
            if base:
                roots.append(Path(base) / "Steam")
        roots += [Path(r"C:\Steam"), Path(r"D:\Steam"), Path(r"D:\Program Files (x86)\Steam")]
    else:
        home = Path.home()
        roots += [
            home / ".steam" / "steam",
            home / ".local" / "share" / "Steam",
            home / "Library" / "Application Support" / "Steam",
        ]
    return roots


def auto_detect_userdata() -> Path | None:
    for root in candidate_steam_roots():
        candidate = root / "userdata"
        if candidate.is_dir():
            return candidate
    return None


# ------------------------------------------------------------ 内容目录检测
CONTENT_SUBPATH = Path("steamapps") / "workshop" / "content" / WORKSHOP_APP_ID


def _library_paths_from_vdf(steam_root: Path) -> list[Path]:
    """读取 steamapps/libraryfolders.vdf,返回其中登记的所有 Steam 库目录。"""
    try:
        text = (steam_root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        data = vdf.loads(text)
    except Exception:
        return []
    root = _ci_get(data, "libraryfolders")
    if not isinstance(root, dict):
        return []
    out: list[Path] = []
    for node in root.values():
        value = _ci_get(node, "path") if isinstance(node, dict) else node  # 旧格式直接是路径字符串
        if isinstance(value, str) and value.strip():
            out.append(Path(value))
    return out


def _drive_guesses() -> list[Path]:
    """在各盘符根目录下猜测常见的 Steam 安装/库目录名(仅 Windows)。"""
    if sys.platform != "win32":
        return []
    out: list[Path] = []
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        drive = Path(f"{letter}:\\")
        if not drive.exists():
            continue
        for name in ("Steam", "SteamLibrary", r"Program Files (x86)\Steam", r"Games\Steam", r"Games\SteamLibrary"):
            out.append(drive / name)
    return out


def detect_content_dirs() -> list[Path]:
    """智能查找壁纸引擎创意工坊内容目录(.../workshop/content/431960),按可信度排序、去重。"""
    roots = candidate_steam_roots()
    libraries: list[Path] = list(roots)
    for root in roots:
        libraries += _library_paths_from_vdf(root)
    libraries += _drive_guesses()
    found: list[Path] = []
    seen: set[str] = set()
    for lib in libraries:
        candidate = lib / CONTENT_SUBPATH
        key = os.path.normcase(os.path.abspath(candidate))
        if key in seen:
            continue
        seen.add(key)
        try:
            if candidate.is_dir():
                found.append(candidate)
        except OSError:
            continue
    return found


def resolve_content_dir(selected: str) -> Path | None:
    """把用户选择的目录规整到 .../content/431960:允许选 Steam/库根目录、workshop、content 等上层目录。"""
    base = Path(selected.strip())
    for rel in (
        Path("."),
        Path(WORKSHOP_APP_ID),
        Path("content") / WORKSHOP_APP_ID,
        Path("workshop") / "content" / WORKSHOP_APP_ID,
        CONTENT_SUBPATH,
    ):
        candidate = base / rel
        try:
            if candidate.name == WORKSHOP_APP_ID and candidate.is_dir():
                return candidate
        except OSError:
            continue
    return None


def resolve_userdata_dir(selected: str) -> Path | None:
    """用户选了 Steam 根目录时自动落到其 userdata 子目录;选的本身就是 userdata 则原样返回。"""
    base = Path(selected.strip())
    try:
        if base.name.lower() == "userdata" and base.is_dir():
            return base
        if (base / "userdata").is_dir():
            return base / "userdata"
    except OSError:
        pass
    return None


@dataclass
class UserdataResolution:
    configured: str | None
    actual: Path | None
    using_fallback: bool


def resolve_userdata(configured_value: str) -> UserdataResolution:
    configured = configured_value.strip()
    if configured:
        if Path(configured).is_dir():
            return UserdataResolution(configured, Path(configured), False)
        return UserdataResolution(configured, auto_detect_userdata(), True)
    return UserdataResolution(None, auto_detect_userdata(), False)


# ------------------------------------------------------------- subscriptions
@dataclass
class Subscription:
    time_subscribed: str
    disabled_locally: bool

    @property
    def active(self) -> bool:
        return not self.disabled_locally


@dataclass
class UserSubscriptions:
    user_id: str
    entries: dict[str, Subscription] = field(default_factory=dict)

    def active_ids(self) -> set[str]:
        return {wid for wid, sub in self.entries.items() if sub.active}


def _ci_get(mapping, name: str):
    """不区分大小写地取键(Valve 文件里的键大小写并不统一)。"""
    if not isinstance(mapping, dict):
        return None
    if name in mapping:
        return mapping[name]
    lowered = name.lower()
    for key, value in mapping.items():
        if isinstance(key, str) and key.lower() == lowered:
            return value
    return None


def parse_subscription_file(path: Path) -> dict[str, Subscription]:
    """解析订阅文件。读不到或损坏时返回空字典。同一 ID 重复出现时最后一条生效。"""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        data = vdf.loads(text)
    except Exception as exc:  # 损坏/不可读:按零订阅处理
        log.warning("订阅文件无法解析 %s: %s", path, exc)
        return {}
    root = _ci_get(data, "subscribedfiles")
    if not isinstance(root, dict):
        return {}
    entries: dict[str, Subscription] = {}
    for node in root.values():
        if not isinstance(node, dict):  # appid、time_last_updated 等标量
            continue
        wid = _ci_get(node, "publishedfileid")
        if not isinstance(wid, str) or not wid.strip():
            continue
        wid = wid.strip()
        when = _ci_get(node, "time_subscribed")
        disabled = _ci_get(node, "disabled_locally")
        entries[wid] = Subscription(
            time_subscribed=when if isinstance(when, str) else "Unknown",
            disabled_locally=(disabled == "1"),
        )
    return entries


def load_users(userdata: Path | None) -> list[UserSubscriptions]:
    """含有订阅文件的用户目录才算用户;按用户 ID 字符串升序。"""
    if userdata is None:
        return []
    try:
        names = sorted(e.name for e in os.scandir(userdata) if e.is_dir())
    except OSError:
        return []
    users: list[UserSubscriptions] = []
    for name in names:
        sub_file = Path(userdata) / name / "ugc" / SUBSCRIPTION_FILE
        if sub_file.is_file():
            users.append(UserSubscriptions(name, parse_subscription_file(sub_file)))
    return users


def parse_installed_manifest(path: Path | None) -> set[str]:
    if path is None:
        return set()
    try:
        data = vdf.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return set()
    root = _ci_get(data, "AppWorkshop")
    installed = _ci_get(root, "WorkshopItemsInstalled")
    if not isinstance(installed, dict):
        return set()
    return {str(k) for k in installed}


class SubscriptionCache:
    """按 userdata 路径缓存各用户订阅数据,默认 30 秒过期,可手动失效。"""

    def __init__(self, ttl: float = CACHE_TTL_SECONDS, clock=time.monotonic):
        self.ttl = ttl
        self._clock = clock
        self._lock = threading.Lock()
        self._key: str | None = None
        self._stamp = 0.0
        self._users: list[UserSubscriptions] = []

    def invalidate(self) -> None:
        with self._lock:
            self._key = None

    def users_for(self, userdata: Path | None) -> list[UserSubscriptions]:
        key = str(userdata) if userdata is not None else ""
        with self._lock:
            fresh = self._key == key and (self._clock() - self._stamp) < self.ttl
            if not fresh:
                self._users = load_users(userdata)
                self._key = key
                self._stamp = self._clock()
            return self._users
