"""内容目录的智能查找、目录规整与“浏览目录”接口。"""
from pathlib import Path

from wpmanager import dialogs, steam
from wpmanager.web import create_app


def make_library(root: Path) -> Path:
    content = root / "steamapps" / "workshop" / "content" / "431960"
    content.mkdir(parents=True)
    return content


def test_resolve_content_dir_accepts_various_levels(tmp_path):
    content = make_library(tmp_path / "lib")
    lib = tmp_path / "lib"
    for selected in (
        content,
        content.parent,  # .../content
        content.parent.parent,  # .../workshop
        lib / "steamapps",
        lib,
    ):
        assert steam.resolve_content_dir(str(selected)) == content, selected
    assert steam.resolve_content_dir(str(tmp_path / "nope")) is None
    assert steam.resolve_content_dir(str(tmp_path)) is None


def test_resolve_userdata_dir(tmp_path):
    (tmp_path / "Steam" / "userdata").mkdir(parents=True)
    assert steam.resolve_userdata_dir(str(tmp_path / "Steam")) == tmp_path / "Steam" / "userdata"
    assert steam.resolve_userdata_dir(str(tmp_path / "Steam" / "userdata")) == tmp_path / "Steam" / "userdata"
    assert steam.resolve_userdata_dir(str(tmp_path)) is None


def test_detect_content_dirs_follows_libraryfolders_and_dedupes(tmp_path, monkeypatch):
    steam_root = tmp_path / "Steam"
    main = make_library(steam_root)
    extra = make_library(tmp_path / "SteamLibrary")
    lib_vdf = (
        '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n\t"1"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n'
        % (str(steam_root).replace("\\", "\\\\"), str(tmp_path / "SteamLibrary").replace("\\", "\\\\"))
    )
    (steam_root / "steamapps" / "libraryfolders.vdf").write_text(lib_vdf, encoding="utf-8")
    monkeypatch.setattr(steam, "candidate_steam_roots", lambda: [steam_root, steam_root])
    monkeypatch.setattr(steam, "_drive_guesses", lambda: [])
    assert steam.detect_content_dirs() == [main, extra]


def test_detect_paths_endpoint(tmp_path, monkeypatch):
    content = make_library(tmp_path / "Steam")
    monkeypatch.setattr(steam, "detect_content_dirs", lambda: [content])
    monkeypatch.setattr(steam, "auto_detect_userdata", lambda: None)
    client = create_app(data_dir=tmp_path / "data").test_client()
    body = client.get("/api/detect-paths").get_json()
    assert body["data"] == {"content_dirs": [str(content)], "userdata": None}


def test_browse_directory_resolves_selection(tmp_path, monkeypatch):
    content = make_library(tmp_path / "lib")
    client = create_app(data_dir=tmp_path / "data").test_client()
    monkeypatch.setattr(dialogs, "pick_directory", lambda initial, title: str(tmp_path / "lib"))
    data = client.post("/api/browse-directory", json={"kind": "content"}).get_json()["data"]
    assert data == {"path": str(content), "cancelled": False, "resolved": True}

    monkeypatch.setattr(dialogs, "pick_directory", lambda initial, title: str(tmp_path))
    data = client.post("/api/browse-directory", json={"kind": "content"}).get_json()["data"]
    assert data == {"path": str(tmp_path), "cancelled": False, "resolved": False}


def test_browse_directory_cancel_bad_kind_and_unavailable(tmp_path, monkeypatch):
    client = create_app(data_dir=tmp_path / "data").test_client()
    monkeypatch.setattr(dialogs, "pick_directory", lambda initial, title: None)
    assert client.post("/api/browse-directory", json={"kind": "content"}).get_json()["data"] == {
        "path": None, "cancelled": True}
    assert client.post("/api/browse-directory", json={"kind": "x"}).status_code == 400

    def boom(initial, title):
        raise dialogs.DialogUnavailable("nope")

    monkeypatch.setattr(dialogs, "pick_directory", boom)
    resp = client.post("/api/browse-directory", json={"kind": "userdata"})
    assert resp.status_code == 500 and resp.get_json()["success"] is False
