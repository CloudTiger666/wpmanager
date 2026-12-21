"""数据目录与配置/历史文件路径。

开发环境下数据放在项目根目录;打包(frozen)后放在 ``%APPDATA%\\wpmanager``。
所有读写配置、搜索历史的代码都应通过本模块取得路径,而不是使用相对路径。
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

CONFIG_NAME = "config.json"
HISTORY_NAME = "search_history.json"

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """模板、静态资源、默认配置所在目录。"""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", PROJECT_ROOT))
    return PROJECT_ROOT


def default_data_dir() -> Path:
    if is_frozen():
        appdata = os.environ.get("APPDATA") or str(Path.home())
        return Path(appdata) / "wpmanager"
    return PROJECT_ROOT


def prepare_data_dir(data_dir: Path | None = None) -> Path:
    """确保数据目录存在;打包版首次运行时复制内置默认配置(只复制一次)。"""
    d = Path(data_dir) if data_dir is not None else default_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    cfg = d / CONFIG_NAME
    if is_frozen() and data_dir is None and not cfg.exists():
        bundled = resource_dir() / CONFIG_NAME
        if bundled.is_file():
            shutil.copyfile(bundled, cfg)
    return d


def config_path(data_dir: Path) -> Path:
    return Path(data_dir) / CONFIG_NAME


def history_path(data_dir: Path) -> Path:
    return Path(data_dir) / HISTORY_NAME
