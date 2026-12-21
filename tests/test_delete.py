"""规格 §3.1:删除边界。"""
import os
import stat
import subprocess
import sys

import pytest

from conftest import make_wallpaper

OK = {"success": True, "message": "Wallpaper deleted successfully"}
FAIL = {"success": False, "message": "Failed to delete wallpaper"}


@pytest.fixture
def fx(env):
    make_wallpaper(env.content, "100", {"title": "a"}, {"x/y.bin": 10})
    make_wallpaper(env.content, "200", {"title": "b"}, {"z.bin": 10})
    (env.workshop / "sentinel.txt").write_text("keep me")
    (env.content / "notes").mkdir()
    env.start()
    return env


def delete(env, wid):
    resp = env.client.delete(f"/api/wallpapers/{wid}")
    return resp.status_code, resp.get_json()


def test_delete_removes_whole_folder_recursively_and_only_that_folder(fx):
    assert delete(fx, "100") == (200, OK)
    assert not (fx.content / "100").exists()
    assert (fx.content / "200" / "z.bin").exists() and (fx.content / "notes").is_dir()


def test_repeated_delete_returns_failure_with_http_200(fx):
    assert delete(fx, "100")[1] == OK
    assert delete(fx, "100") == (200, FAIL)


@pytest.mark.parametrize("wid", ["999", "abc", "100x", "10 0", "٣٣٣", "1_0", "notes", "00100", "-1", "1e2"])
def test_non_numeric_or_missing_ids_fail(fx, wid):
    assert delete(fx, wid) == (200, FAIL)
    assert (fx.content / "100").exists() and (fx.content / "notes").exists()


@pytest.mark.parametrize(
    "wid",
    ["..", "..%5C..", "..%2F..", "..%5C", "%2E%2E", "100%5C..%5C..", "100/..", "../content", "..%5C..%5Cworkshop",
     "%2e%2e%2fcontent", "." , "100%00", "100/../200"],
)
def test_path_traversal_never_deletes_anything_outside_content_dir(fx, wid):
    before = sorted(str(p.relative_to(fx.root)) for p in fx.root.rglob("*"))
    resp = fx.client.delete(f"/api/wallpapers/{wid}")
    assert resp.status_code in (200, 308, 400, 404)
    if resp.status_code == 200:
        assert resp.get_json()["success"] is False
    after = sorted(str(p.relative_to(fx.root)) for p in fx.root.rglob("*"))
    assert after == before
    assert (fx.workshop / "sentinel.txt").read_text() == "keep me"


def test_service_level_validation_rejects_traversal_strings(fx):
    svc = fx.app.extensions["wp_service"]
    for wid in ["..", "..\\..", "../..", "100/..", "100\\..\\..", "", " 100", "100\n", "/", "\\"]:
        assert svc.delete(wid) is False
    assert (fx.workshop / "sentinel.txt").exists() and (fx.content / "100").exists()


def _make_link(link, target):
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        pass
    if sys.platform == "win32":  # 目录联接不需要特权
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        return r.returncode == 0
    return False


def test_numeric_entry_that_links_outside_the_content_dir_is_not_deleted(fx, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("data")
    link = fx.content / "300"
    if not _make_link(link, outside):
        pytest.skip("无法创建符号链接/目录联接")
    assert delete(fx, "300") == (200, FAIL)
    assert (outside / "precious.txt").read_text() == "data"


def test_link_to_an_identically_named_folder_outside_is_not_deleted(fx, tmp_path):
    # 目标的最后一级名字与 ID 相同,只能靠“必须是内容目录的直接子目录”这一条挡住
    outside = tmp_path / "elsewhere" / "300"
    outside.mkdir(parents=True)
    (outside / "precious.txt").write_text("data")
    if not _make_link(fx.content / "300", outside):
        pytest.skip("无法创建符号链接/目录联接")
    assert delete(fx, "300") == (200, FAIL)
    assert (outside / "precious.txt").read_text() == "data"


@pytest.mark.skipif(sys.platform != "win32", reason="只读文件阻止 rmtree 是 Windows 行为")
def test_readonly_file_makes_delete_fail_with_http_200(fx):
    f = fx.content / "200" / "z.bin"
    os.chmod(f, stat.S_IREAD)
    try:
        assert delete(fx, "200") == (200, FAIL)
        assert (fx.content / "200").exists()  # 失败后目录可能仍存在
    finally:
        os.chmod(f, stat.S_IWRITE | stat.S_IREAD)


def test_deleted_wallpaper_disappears_from_listing_stats_and_detail(fx):
    assert delete(fx, "200")[1] == OK
    assert fx.get("/api/wallpapers/200").status_code == 404
    assert fx.data("/api/stats")["total"]["count"] == 1
    assert fx.ids(column="unsubscribed") == ["100"]


def test_server_does_not_refuse_deleting_a_subscribed_wallpaper(populated):
    assert populated.client.delete("/api/wallpapers/100001").get_json() == OK


# ---------------------------------------------------------------- 打开文件夹
def test_open_folder(fx, monkeypatch):
    import wpmanager.service as service

    opened = []
    monkeypatch.setattr(service, "open_in_file_manager", lambda p: opened.append(p) or True)
    assert fx.client.post("/api/wallpapers/100/open-folder").get_json()["success"] is True
    assert opened == [str(fx.content / "100")]

    for wid in ("999", "abc", ".."):
        resp = fx.client.post(f"/api/wallpapers/{wid}/open-folder")
        assert resp.status_code == 200
        assert resp.get_json() == {"success": False, "message": "Failed to open folder"}
    assert len(opened) == 1

    monkeypatch.setattr(service, "open_in_file_manager", lambda p: False)
    assert fx.client.post("/api/wallpapers/100/open-folder").get_json() == {
        "success": False, "message": "Failed to open folder"}
