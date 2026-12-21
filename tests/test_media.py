"""详情页视频媒体定位与流式接口。"""
import os

from conftest import make_wallpaper
from wpmanager.wallpapers import find_video


def pick(folder, meta=None):
    p = find_video(folder, meta)
    return None if p is None else os.path.relpath(p, folder).replace("\\", "/")


def test_file_field_points_to_mp4(env):
    folder = make_wallpaper(
        env.content,
        "1",
        {"title": "clip", "type": "video", "file": "movie.mp4"},
        {"movie.mp4": 64, "other.webm": 32},
    )
    assert pick(folder) == "movie.mp4"


def test_file_path_traversal_is_rejected(env):
    folder = make_wallpaper(
        env.content,
        "1",
        {"title": "bad", "type": "video", "file": "../escape.mp4"},
        {"clip.mp4": 8},
    )
    (env.content / "escape.mp4").write_bytes(b"x" * 8)
    assert pick(folder) == "clip.mp4"  # 穿越失败后回退到顶层


def test_file_non_video_suffix_falls_back(env):
    folder = make_wallpaper(
        env.content,
        "1",
        {"title": "bad", "type": "video", "file": "readme.txt"},
        {"readme.txt": 4, "clip.webm": 8},
    )
    assert pick(folder) == "clip.webm"


def test_top_level_fallback_extension_priority(env):
    folder = make_wallpaper(
        env.content,
        "1",
        {"title": "v", "type": "video"},
        {"b.webm": 8, "a.mp4": 8, "c.mov": 8},
    )
    assert pick(folder) == "a.mp4"  # mp4 优先于 webm/mov


def test_fallback_ignores_subdirectory_videos(env):
    folder = make_wallpaper(
        env.content,
        "1",
        {"title": "v", "type": "video"},
        {"sub/hidden.mp4": 8},
    )
    assert pick(folder) is None


def test_media_endpoint_and_detail_flag(env):
    payload = b"fake-mp4-bytes"
    folder = make_wallpaper(
        env.content,
        "1",
        {"title": "clip", "type": "video", "file": "clip.mp4"},
        {"preview.jpg": 3},
    )
    (folder / "clip.mp4").write_bytes(payload)
    make_wallpaper(env.content, "2", {"title": "scene", "type": "scene"}, {"preview.jpg": 3})
    env.start()

    detail = env.data("/api/wallpapers/1")
    assert detail["media_available"] is True
    assert env.data("/api/wallpapers/2")["media_available"] is False

    resp = env.get("/api/wallpapers/1/media")
    assert resp.status_code == 200 and resp.data == payload and resp.mimetype == "video/mp4"

    ranged = env.get("/api/wallpapers/1/media", headers={"Range": "bytes=0-3"})
    assert ranged.status_code == 206 and ranged.data == payload[:4]

    missing = env.get("/api/wallpapers/2/media")
    assert missing.status_code == 404
    assert missing.get_json() == {"success": False, "error": "Media not available"}


def test_media_traversal_not_served(env):
    make_wallpaper(
        env.content,
        "1",
        {"title": "bad", "type": "video", "file": "../outside.mp4"},
    )
    (env.content / "outside.mp4").write_bytes(b"secret")
    env.start()
    assert env.data("/api/wallpapers/1")["media_available"] is False
    assert env.get("/api/wallpapers/1/media").status_code == 404
