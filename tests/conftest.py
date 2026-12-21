"""测试夹具:在临时目录里构造 Steam 目录结构(内容目录、多个用户的订阅文件、已安装清单)。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wpmanager.web import create_app  # noqa: E402


def make_wallpaper(content: Path, wid: str, project=None, files: dict[str, int] | None = None) -> Path:
    """project: dict -> 写成 JSON;str/bytes -> 原样写入;None -> 不创建 project.json。
    files: {相对路径: 字节数}。"""
    folder = content / wid
    folder.mkdir(parents=True, exist_ok=True)
    if project is not None:
        target = folder / "project.json"
        if isinstance(project, (bytes, bytearray)):
            target.write_bytes(bytes(project))
        elif isinstance(project, str):
            target.write_text(project, encoding="utf-8")
        else:
            target.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
    for rel, size in (files or {}).items():
        f = folder / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x" * size)
    return folder


def subs_text(entries, extra_root: str = '\t"appid"\t\t"431960"\n\t"time_last_updated"\t\t"1700000000"\n') -> str:
    """entries: [(id, time_subscribed|None, disabled_locally|None)] -> Valve KeyValues 文本。"""
    lines = ['"subscribedfiles"', "{", extra_root.rstrip("\n")]
    for i, (wid, when, disabled) in enumerate(entries):
        lines.append(f'\t"{i}"')
        lines.append("\t{")
        lines.append(f'\t\t"publishedfileid"\t\t"{wid}"')
        if when is not None:
            lines.append(f'\t\t"time_subscribed"\t\t"{when}"')
        if disabled is not None:
            lines.append(f'\t\t"disabled_locally"\t\t"{disabled}"')
        lines.append("\t}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def write_subs(userdata: Path, uid: str, entries=None, raw: str | None = None) -> Path:
    ugc = userdata / uid / "ugc"
    ugc.mkdir(parents=True, exist_ok=True)
    f = ugc / "431960_subscriptions.vdf"
    f.write_text(raw if raw is not None else subs_text(entries or []), encoding="utf-8")
    return f


def write_manifest(workshop: Path, ids) -> Path:
    workshop.mkdir(parents=True, exist_ok=True)
    body = "".join(f'\t\t"{i}"\n\t\t{{\n\t\t\t"size"\t\t"1"\n\t\t}}\n' for i in ids)
    f = workshop / "appworkshop_431960.acf"
    f.write_text(
        '"AppWorkshop"\n{\n\t"appid"\t\t"431960"\n\t"WorkshopItemsInstalled"\n\t{\n' + body + "\t}\n}\n",
        encoding="utf-8",
    )
    return f


class Env:
    """一个可操作的测试环境。"""

    def __init__(self, root: Path):
        self.root = root
        self.steam = root / "steam"
        self.workshop = self.steam / "steamapps" / "workshop"
        self.content = self.workshop / "content" / "431960"
        self.userdata = self.steam / "userdata"
        self.data_dir = root / "data"
        self.content.mkdir(parents=True)
        self.userdata.mkdir(parents=True)
        self.app = None
        self.client = None

    def start(self, **config):
        cfg = {
            "steam_library_path": str(self.content),
            "steam_userdata_path": str(self.userdata),
        }
        cfg.update(config)
        self.app = create_app(config=cfg, data_dir=self.data_dir)
        self.client = self.app.test_client()
        return self.client

    # 便捷方法
    def get(self, url, **kw):
        return self.client.get(url, **kw)

    def data(self, url, **kw):
        resp = self.client.get(url, **kw)
        body = resp.get_json()
        assert body["success"] is True, body
        return body["data"]

    def ids(self, url_args: str = "", column: str = "subscribed") -> list[str]:
        d = self.data("/api/wallpapers?page_size=0" + url_args)
        return [w["id"] for w in d[column]["wallpapers"]]


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


@pytest.fixture
def populated(env):
    """五个壁纸 + 三个“用户”(其中一个订阅文件损坏)+ 一个没有订阅文件的用户目录。"""
    c = env.content
    make_wallpaper(c, "100001", {"title": "Alpha Scene", "type": "Scene", "contentrating": "Everyone"}, {"a.bin": 3000})
    make_wallpaper(c, "100002", {"title": "beta video", "type": "video", "contentrating": "Mature"}, {"a.bin": 2000})
    make_wallpaper(c, "100003", {"title": "Gamma", "type": "web", "contentrating": "mature"}, {"a.bin": 1000})
    make_wallpaper(c, "100004", None, {"a.bin": 500})
    make_wallpaper(c, "100005", {"title": "Delta", "type": "application", "contentrating": "Questionable"}, {"a.bin": 100})
    (c / "notes").mkdir()  # 非数字目录与散落文件应被忽略
    (c / "readme.txt").write_text("x")

    u = env.userdata
    write_subs(u, "1128121145", [("100001", "1700000001", "0"), ("100002", "1700000002", "1")])
    write_subs(u, "720074591", [("100002", "1700000003", "0"), ("100005", None, "0"), ("999999", "1", "0")])
    write_subs(u, "42", raw="this is { not valid vdf ]]]")
    (u / "77").mkdir()  # 没有 ugc/订阅文件:不算用户
    env.start()
    return env
