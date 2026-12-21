"""规格 §5:预览图查找。"""
import os

import pytest

from conftest import make_wallpaper
from wpmanager.wallpapers import FALLBACK_MAX_BYTES, find_preview


def pick(folder):
    p = find_preview(folder)
    return None if p is None else os.path.relpath(p, folder).replace("\\", "/")


def test_standard_name_priority_jpg_jpeg_png_gif_webp_bmp_tga(env):
    names = ["tga", "bmp", "webp", "gif", "png", "jpeg", "jpg"]
    folder = make_wallpaper(env.content, "1", None)
    for n in names:
        (folder / f"preview.{n}").write_bytes(b"x")
        assert pick(folder) == f"preview.{n}"  # 每次新增一个更高优先级的扩展名


def test_standard_name_order_differs_from_fallback_order(env):
    # 标准名:webp 优先于 bmp;回退扫描:bmp 优先于 webp
    std = make_wallpaper(env.content, "1", None, {"preview.webp": 1, "preview.bmp": 1})
    assert pick(std) == "preview.webp"
    fb = make_wallpaper(env.content, "2", None, {"cover.webp": 1, "cover.bmp": 1})
    assert pick(fb) == "cover.bmp"


def test_standard_name_has_no_size_limit(env):
    folder = make_wallpaper(env.content, "1", None, {"other.png": 10})
    with open(folder / "preview.jpg", "wb") as f:
        f.truncate(FALLBACK_MAX_BYTES + 1024 * 1024)  # 稀疏文件,> 50MiB
    assert pick(folder) == "preview.jpg"


def test_standard_name_only_counts_in_top_level(env):
    folder = make_wallpaper(env.content, "1", None, {"sub/preview.png": 1, "top.jpg": 1})
    assert pick(folder) == "top.jpg"  # 子目录里的 preview.png 不是标准名,按回退规则 jpg 胜出


def test_standard_name_is_case_insensitive(env):
    folder = make_wallpaper(env.content, "1", None, {"PREVIEW.JPG": 1, "a.bmp": 1})
    assert pick(folder).lower() == "preview.jpg"


def test_fallback_size_boundary_is_50_mib_inclusive(env):
    folder = make_wallpaper(env.content, "1", None)
    with open(folder / "ok.jpg", "wb") as f:
        f.truncate(FALLBACK_MAX_BYTES)
    with open(folder / "big.png", "wb") as f:
        f.truncate(FALLBACK_MAX_BYTES + 1)
    assert pick(folder) == "ok.jpg"
    (folder / "ok.jpg").unlink()
    assert pick(folder) is None  # 只剩多一个字节的图片


def test_fallback_accepts_empty_files(env):
    folder = make_wallpaper(env.content, "1", None, {"empty.png": 0})
    assert pick(folder) == "empty.png"


@pytest.mark.parametrize("name", ["a.svg", "a.tif", "a.tiff", "a.ico", "a.avif", "a.jfif", "a.apng", "a.mp4", "a.json"])
def test_non_image_extensions_are_never_previews(env, name):
    folder = make_wallpaper(env.content, "1", {"title": "x"}, {name: 5})
    assert pick(folder) is None


def test_fallback_extension_priority_and_top_level_preference(env):
    folder = make_wallpaper(env.content, "1", None, {"a.png": 1, "sub/b.jpg": 1})
    assert pick(folder) == "sub/b.jpg"  # 扩展名优先级高于目录深度
    folder = make_wallpaper(env.content, "2", None, {"sub/a.jpg": 1, "z.jpg": 1})
    assert pick(folder) == "z.jpg"  # 同扩展名:顶层优先
    folder = make_wallpaper(env.content, "3", None, {"b.jpg": 1, "a.jpg": 1, "c.jpg": 1})
    assert pick(folder) == "a.jpg"  # 同目录:文件名升序


def test_fallback_extension_matching_is_case_insensitive(env):
    folder = make_wallpaper(env.content, "1", None, {"THUMB.PNG": 1})
    assert pick(folder) == "THUMB.PNG"


def test_preview_endpoint_returns_raw_bytes_with_content_type(env):
    folder = make_wallpaper(env.content, "1", {"title": "x"})
    payload = b"\x89PNG\r\n raw bytes"
    (folder / "preview.png").write_bytes(payload)
    make_wallpaper(env.content, "2", {"title": "y"}).joinpath("anim.gif").write_bytes(b"GIF89a")
    make_wallpaper(env.content, "3", {"title": "z"})
    env.start()

    resp = env.get("/api/wallpapers/1/preview")
    assert resp.status_code == 200 and resp.data == payload and resp.mimetype == "image/png"
    gif = env.get("/api/wallpapers/2/preview")
    assert gif.mimetype == "image/gif" and gif.data == b"GIF89a"

    for wid in ("3", "999", "abc", "1x"):
        r = env.get(f"/api/wallpapers/{wid}/preview")
        assert r.status_code == 404
        assert r.get_json() == {"success": False, "error": "Preview not available"}


def test_preview_flags_in_list_and_detail_match_the_selected_file(env):
    make_wallpaper(env.content, "1", {"title": "a"}, {"preview.jpg": 3})
    make_wallpaper(env.content, "2", {"title": "b"}, {"preview.gif": 3})
    make_wallpaper(env.content, "3", {"title": "c"}, {"x.svg": 3})
    env.start()
    d = env.data("/api/wallpapers?page_size=0")["unsubscribed"]["wallpapers"]
    flags = {w["id"]: (w["preview_available"], w["preview_type"]) for w in d}
    assert flags == {"1": (True, "image"), "2": (True, "gif"), "3": (False, None)}
    detail = env.data("/api/wallpapers/2")
    assert (detail["preview_available"], detail["preview_type"]) == (True, "gif")
