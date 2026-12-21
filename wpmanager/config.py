"""配置的读取、校验与持久化。"""
from __future__ import annotations

import copy
import json
import os
import shutil
import threading
from pathlib import Path
from typing import Any

# 只有这些键会被持久化、也只有这些键会出现在 GET /api/config 中
CONFIG_KEYS = (
    "steam_library_path",
    "steam_userdata_path",
    "workshop_file",
    "content_path",
    "server",
    "preview",
    "theme",
)
STRING_KEYS = ("steam_library_path", "steam_userdata_path", "workshop_file", "content_path")
DEFAULT_SERVER = {"host": "127.0.0.1", "port": 6789, "debug": True}
THEMES = ("light", "dark")
DEFAULT_THEME = "light"


class ConfigError(ValueError):
    """请求的配置值非法。"""


def _read_file(path: Path) -> dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: data[k] for k in CONFIG_KEYS if k in data}


def _normalize_server(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError("server 必须是对象")
    out: dict[str, Any] = {}
    if "host" in value:
        if not isinstance(value["host"], str):
            raise ConfigError("server.host 必须是字符串")
        out["host"] = value["host"]
    if "port" in value:
        port = value["port"]
        if isinstance(port, bool):
            raise ConfigError("server.port 必须是整数")
        try:
            port = int(port)
        except (TypeError, ValueError):
            raise ConfigError("server.port 必须是整数") from None
        if not 1 <= port <= 65535:
            raise ConfigError("server.port 超出范围")
        out["port"] = port
    if "debug" in value:
        if not isinstance(value["debug"], bool):
            raise ConfigError("server.debug 必须是布尔值")
        out["debug"] = value["debug"]
    return out


def _validate(payload: dict[str, Any]) -> dict[str, Any]:
    """从请求里取出白名单键并校验类型;其余键静默忽略。"""
    clean: dict[str, Any] = {}
    for key in CONFIG_KEYS:
        if key not in payload:
            continue
        value = payload[key]
        if key in STRING_KEYS:
            if value is None:
                value = ""
            if not isinstance(value, str):
                raise ConfigError(f"{key} 必须是字符串")
            clean[key] = value
        elif key == "server":
            clean[key] = _normalize_server(value)
        elif key == "theme":
            if value not in THEMES:
                raise ConfigError("theme 只能是 light 或 dark")
            clean[key] = value
        else:  # preview
            if not isinstance(value, dict):
                raise ConfigError("preview 必须是对象")
            clean[key] = value
    return clean


def _apply(base: dict[str, Any], clean: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in clean.items():
        if key == "server":
            server = dict(merged.get("server") or {}) if isinstance(merged.get("server"), dict) else {}
            server.update(value)
            merged["server"] = server
        else:
            merged[key] = copy.deepcopy(value)
    return merged


class ConfigStore:
    def __init__(self, path: Path, overrides: dict[str, Any] | None = None):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._runtime = _read_file(self.path)
        if overrides:
            self._runtime = _apply(self._runtime, _validate(overrides))

    # ---- 读取 ----
    def snapshot(self) -> dict[str, Any]:
        """返回包含全部白名单键的配置(未设置的键给默认值)。"""
        with self._lock:
            data = copy.deepcopy(self._runtime)
        out: dict[str, Any] = {}
        for key in STRING_KEYS:
            value = data.get(key)
            out[key] = value if isinstance(value, str) else ""
        server = dict(DEFAULT_SERVER)
        if isinstance(data.get("server"), dict):
            server.update(data["server"])
        out["server"] = server
        preview = data.get("preview")
        out["preview"] = preview if isinstance(preview, dict) else {}
        theme = data.get("theme")
        out["theme"] = theme if theme in THEMES else DEFAULT_THEME
        return out

    def get_str(self, key: str) -> str:
        return self.snapshot()[key].strip()

    # ---- 写入 ----
    def update(self, payload: dict[str, Any]) -> None:
        clean = _validate(payload)
        with self._lock:
            new_file = _apply(_read_file(self.path), clean)
            self._write(new_file)
            self._runtime = _apply(self._runtime, clean)

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            shutil.copyfile(self.path, self.path.with_name(self.path.name + ".bak"))
        tmp = self.path.with_name(self.path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, self.path)
