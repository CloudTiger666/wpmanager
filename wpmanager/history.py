"""搜索历史:最新在前、去重(区分大小写)、最多 20 条。"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

MAX_ITEMS = 20


class HistoryStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _read(self) -> list[str]:
        try:
            with open(self.path, "r", encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [x for x in data if isinstance(x, str)][:MAX_ITEMS]

    def _write(self, items: list[str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(items, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def list(self) -> list[str]:
        with self._lock:
            return self._read()

    def add(self, keyword: str) -> list[str]:
        keyword = keyword.strip()
        with self._lock:
            items = [x for x in self._read() if x != keyword]
            items.insert(0, keyword)
            items = items[:MAX_ITEMS]
            self._write(items)
            return items

    def clear(self) -> list[str]:
        with self._lock:
            self._write([])
            return []
