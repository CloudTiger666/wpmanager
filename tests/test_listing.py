"""规格 §0.3、§2:元数据、列表、筛选、分页。"""
import json
import os

import pytest

from conftest import make_wallpaper, write_subs
from wpmanager.wallpapers import format_size


def all_ids(env, args=""):
    d = env.data("/api/wallpapers?page_size=0" + args)
    return sorted(w["id"] for col in ("subscribed", "unsubscribed") for w in d[col]["wallpapers"])


def item(env, wid):
    return env.data(f"/api/wallpapers/{wid}")


# ---------------------------------------------------------------- 元数据与标签
def test_item_fields_and_labels(populated):
    w = item(populated, "100001")
    assert w["id"] == "100001" and w["title"] == "Alpha Scene"
    assert (w["type"], w["type_label"]) == ("scene", "场景")  # 输出转小写
    assert (w["content_rating"], w["content_rating_label"]) == ("Everyone", "大众级")
    assert w["path"] == os.path.abspath(populated.content / "100001")
    assert w["preview_available"] is False and w["preview_type"] is None
    for key in ("size", "size_formatted", "subscribed", "subscribed_by_users", "total_users"):
        assert key in w


@pytest.mark.parametrize(
    "wid,wtype,tlabel,rating,rlabel",
    [
        ("100002", "video", "视频", "Mature", "成人级(R-18)"),
        ("100003", "web", "网页", "mature", "未分级"),  # 小写 mature 不规范化
        ("100004", None, "未知", None, "未分级"),
        ("100005", "application", "未知", "Questionable", "家长指导级"),
    ],
)
def test_type_and_rating_labels(populated, wid, wtype, tlabel, rating, rlabel):
    w = item(populated, wid)
    assert (w["type"], w["type_label"], w["content_rating"], w["content_rating_label"]) == (wtype, tlabel, rating, rlabel)


def test_missing_title_falls_back_to_id_but_empty_and_blank_titles_are_kept(env):
    make_wallpaper(env.content, "1", {"type": "scene"})
    make_wallpaper(env.content, "2", {"title": ""})
    make_wallpaper(env.content, "3", {"title": "   "})
    env.start()
    assert [item(env, i)["title"] for i in "123"] == ["ID: 1", "", "   "]


def test_size_is_sum_of_all_files_including_project_json_and_subfolders(env):
    make_wallpaper(env.content, "10", {"title": "t"}, {"a": 100, "sub/b": 200, "sub/deep/c": 300})
    env.start()
    project_bytes = (env.content / "10" / "project.json").stat().st_size
    assert item(env, "10")["size"] == 600 + project_bytes


@pytest.mark.parametrize(
    "n,text",
    [(0, "0.0 B"), (512, "512.0 B"), (1024, "1.0 KB"), (512000, "500.0 KB"), (1028200, "1004.1 KB"),
     (3040870, "2.9 MB"), (2 * 1024 ** 2, "2.0 MB"), (5 * 1024 ** 3, "5.0 GB")],
)
def test_format_size(n, text):
    assert format_size(n) == text


@pytest.mark.parametrize(
    "project",
    [
        "{ not json",
        b"\xef\xbb\xbf" + b'{"title": "bom", "type": "scene", "contentrating": "Everyone"}',
        "[1, 2, 3]",
        '"just a string"',
        {"title": 12345, "type": ["scene"], "contentrating": {"x": 1}},
        None,
    ],
)
def test_broken_project_json_is_treated_as_all_fields_missing(env, project):
    make_wallpaper(env.content, "20", project)
    make_wallpaper(env.content, "21", {"title": "healthy", "type": "scene", "contentrating": "Everyone"})
    env.start()
    w = item(env, "20")
    assert (w["title"], w["type"], w["content_rating"]) == ("ID: 20", None, None)
    # 不得影响整个列表,搜索/筛选同样不能 500
    assert all_ids(env) == ["20", "21"]
    assert all_ids(env, "&search=heal") == ["21"]
    assert all_ids(env, "&wallpaper_type=none&content_rating=none") == ["20"]


# ---------------------------------------------------------------- 扫描
def test_only_numeric_directories_are_wallpapers_and_scan_is_live(populated):
    assert all_ids(populated) == ["100001", "100002", "100003", "100004", "100005"]
    make_wallpaper(populated.content, "100006", {"title": "new"})
    (populated.content / "12ab").mkdir()
    assert all_ids(populated) == ["100001", "100002", "100003", "100004", "100005", "100006"]
    import shutil

    shutil.rmtree(populated.content / "100003")
    assert "100003" not in all_ids(populated)


def test_each_column_is_sorted_by_size_descending(populated):
    d = populated.data("/api/wallpapers?page_size=0")
    for col in ("subscribed", "unsubscribed"):
        sizes = [w["size"] for w in d[col]["wallpapers"]]
        assert sizes == sorted(sizes, reverse=True) and len(sizes) > 1


def test_empty_missing_or_blank_content_directory_is_not_an_error(env):
    env.start()
    assert env.data("/api/stats")["total"]["count"] == 0
    env.start(steam_library_path=str(env.root / "missing"))
    assert env.data("/api/wallpapers")["subscribed"]["total"] == 0
    assert env.get("/api/wallpapers/1").status_code == 404
    env.start(steam_library_path="")
    d = env.data("/api/wallpapers")
    assert d["subscribed"]["wallpapers"] == [] and d["unsubscribed"]["wallpapers"] == []
    assert env.data("/api/stats")["total"] == {"count": 0, "size": 0, "size_formatted": "0.0 B"}
    assert env.data("/api/steam-paths")["content_path"] == "."


# ---------------------------------------------------------------- 搜索
def test_search_is_case_insensitive_substring_and_trimmed(populated):
    assert all_ids(populated, "&search=ALPHA") == ["100001"]
    assert all_ids(populated, "&search=%20%20beta%20") == ["100002"]
    assert all_ids(populated, "&search=a") == ["100001", "100002", "100003", "100005"]  # Alpha/beta/Gamma/Delta


def test_search_matches_displayed_title_including_fallback_title(populated):
    assert all_ids(populated, "&search=ID:") == ["100004"]
    assert all_ids(populated, "&search=ID:%20100004") == ["100004"]
    # 有真实标题的壁纸不能用数字 ID 搜到
    assert all_ids(populated, "&search=100001") == []


def test_search_is_case_insensitive_for_non_ascii(env):
    make_wallpaper(env.content, "30", {"title": "Ärger Ünder"})
    make_wallpaper(env.content, "31", {"title": "夏日 Summer"})
    env.start()
    assert all_ids(env, "&search=%C3%A4rger") == ["30"]
    assert all_ids(env, "&search=%C3%9CNDER") == ["30"]
    assert all_ids(env, "&search=%E5%A4%8F%E6%97%A5") == ["31"]


def test_blank_search_means_no_filter(populated):
    assert len(all_ids(populated, "&search=%20%20")) == 5


# ---------------------------------------------------------------- 类型与年龄分级
def test_type_filter(populated):
    assert all_ids(populated, "&wallpaper_type=scene") == ["100001"]
    assert all_ids(populated, "&wallpaper_type=none") == ["100004"]
    assert all_ids(populated, "&wallpaper_type=application") == ["100005"]
    assert all_ids(populated, "&wallpaper_type=SCENE") == []  # 参数区分大小写
    assert len(all_ids(populated, "&wallpaper_type=")) == 5


def test_content_rating_filter_is_exact_and_case_sensitive(populated):
    assert all_ids(populated, "&content_rating=Mature") == ["100002"]  # 小写 mature 的不匹配
    assert all_ids(populated, "&content_rating=mature") == ["100003"]
    assert all_ids(populated, "&content_rating=none") == ["100004"]
    assert all_ids(populated, "&content_rating=Everyone") == ["100001"]
    assert all_ids(populated, "&content_rating=Weird") == []


def test_empty_string_type_and_rating_match_neither_none_nor_standard_values(env):
    make_wallpaper(env.content, "40", {"title": "e", "type": "", "contentrating": ""})
    env.start()
    for q in ("&wallpaper_type=none", "&wallpaper_type=scene", "&content_rating=none", "&content_rating=Everyone"):
        assert all_ids(env, q) == []
    assert all_ids(env) == ["40"]


def test_filters_combine_with_and(populated):
    assert all_ids(populated, "&search=a&wallpaper_type=video&content_rating=Mature") == ["100002"]
    assert all_ids(populated, "&search=alpha&wallpaper_type=video") == []


def _write_workshop_cache(env, wallpapers=None, raw=None):
    path = env.steam / "steamapps" / "common" / "wallpaper_engine" / "bin" / "workshopcache.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = raw if raw is not None else json.dumps({"wallpapers": wallpapers})
    path.write_text(text, encoding="utf-8")
    return path


def test_workshop_cache_type_overrides_project_json_and_falls_back(env):
    make_wallpaper(env.content, "200", {"title": "preset", "contentrating": "Mature"})  # project 无 type
    make_wallpaper(env.content, "201", {"title": "keep", "type": "video", "contentrating": "Everyone"})
    make_wallpaper(env.content, "202", {"title": "override", "type": "video", "contentrating": "Everyone"})
    make_wallpaper(env.content, "203", {"title": "no cache type", "type": "scene"})
    _write_workshop_cache(env, [
        {"workshopid": "200", "type": "Web", "tags": "Mature"},
        {"workshopid": "202", "type": "Scene", "tags": "Everyone"},
        {"workshopid": "203", "tags": "Everyone"},  # 有条目但无 type
        {"workshopid": "204", "type": "Video"},  # 不在磁盘上
    ])
    env.start()

    assert (item(env, "200")["type"], item(env, "200")["type_label"]) == ("web", "网页")
    assert item(env, "201")["type"] == "video"  # 缓存里没有这条
    assert (item(env, "202")["type"], item(env, "202")["type_label"]) == ("scene", "场景")
    assert item(env, "203")["type"] == "scene"
    assert all_ids(env, "&wallpaper_type=web") == ["200"]
    assert set(all_ids(env, "&wallpaper_type=scene")) == {"202", "203"}
    assert all_ids(env, "&wallpaper_type=none") == []

    cache = env.steam / "steamapps" / "common" / "wallpaper_engine" / "bin" / "workshopcache.json"
    cache.write_text("{ not json", encoding="utf-8")
    assert item(env, "200")["type"] is None  # 损坏的缓存退回 project.json
    assert item(env, "202")["type"] == "video"


def test_workshop_cache_rating_overrides_project_json_and_falls_back(env):
    make_wallpaper(env.content, "100", {"title": "raised", "type": "video", "contentrating": "Everyone"})
    make_wallpaper(env.content, "101", {"title": "untouched", "type": "video", "contentrating": "Everyone"})
    make_wallpaper(env.content, "102", {"title": "filled", "type": "video"})
    make_wallpaper(env.content, "103", {"title": "no rating tag", "type": "video", "contentrating": "Questionable"})
    make_wallpaper(env.content, "104", {"title": "lowercase tag", "type": "video", "contentrating": "Everyone"})
    cache = _write_workshop_cache(env, [
        {"workshopid": "100", "tags": "Wallpaper, Video, 2560 x 1440, Girls, Mature, Workshop"},
        {"workshopid": "102", "tags": "Everyone,Mature"},  # 多个分级取最后一个
        {"workshopid": "103", "tags": "Wallpaper,Video,Girls"},
        {"workshopid": "104", "tags": "mature"},  # 小写不是工坊分级标签
        {"workshopid": 105, "tags": "Mature"},  # 不在磁盘上
    ])
    env.start()

    assert (item(env, "100")["content_rating"], item(env, "100")["content_rating_label"]) == ("Mature", "成人级(R-18)")
    assert item(env, "101")["content_rating"] == "Everyone"  # 缓存里没有这条
    assert item(env, "102")["content_rating"] == "Mature"
    assert item(env, "103")["content_rating"] == "Questionable"
    assert item(env, "104")["content_rating"] == "Everyone"
    assert all_ids(env, "&content_rating=Mature") == ["100", "102"]
    assert all_ids(env, "&content_rating=Everyone") == ["101", "104"]
    assert all_ids(env, "&content_rating=none") == []

    cache.write_text("{ not json", encoding="utf-8")
    assert item(env, "100")["content_rating"] == "Everyone"  # 损坏的缓存退回 project.json

    _write_workshop_cache(env, [{"workshopid": "100", "tags": "Questionable"}])
    assert item(env, "100")["content_rating"] == "Questionable"  # 文件更新后重新读取


def test_workshop_cache_title_url_favorite_and_size(env):
    from urllib.parse import quote

    make_wallpaper(env.content, "100", {"title": "文件标题", "type": "video", "contentrating": "Everyone"}, {"a.bin": 3000})
    make_wallpaper(env.content, "101", {"title": "只有文件", "type": "video"}, {"a.bin": 100})
    make_wallpaper(env.content, "102", {"title": "未收藏", "type": "scene"}, {"a.bin": 50})
    _write_workshop_cache(env, [
        {
            "workshopid": "100",
            "title": "工坊标题",
            "tags": "Mature",
            "favorite": True,
            "filesize": 50,
            "workshopurl": "steam://url/CommunityFilePage/100",
        },
        {
            "workshopid": "102",
            "title": "另一个",
            "tags": "Everyone",
            "favorite": False,
            "filesize": 999999,
            "workshopurl": "javascript:alert(1)",
        },
    ])
    env.start()

    loved = item(env, "100")
    assert loved["title"] == "工坊标题"
    assert loved["id"] == "100"
    assert loved["favorite"] is True
    assert loved["workshop_url"] == "steam://url/CommunityFilePage/100"
    assert loved["size"] == 50
    assert loved["content_rating"] == "Mature"

    plain = item(env, "101")
    project_bytes = (env.content / "101" / "project.json").stat().st_size
    assert (plain["title"], plain["id"], plain["favorite"]) == ("只有文件", "101", False)
    assert plain["workshop_url"] == "steam://url/CommunityFilePage/101"
    assert plain["size"] == 100 + project_bytes  # 没有 filesize，按目录计算

    hidden = item(env, "102")
    assert hidden["favorite"] is False
    assert hidden["size"] == 999999
    assert hidden["workshop_url"] == "steam://url/CommunityFilePage/102"  # 非法链接按 ID 重拼

    assert all_ids(env, "&favorite=1") == ["100"]
    assert all_ids(env, "&search=" + quote("工坊")) == ["100"]
    assert all_ids(env, "&search=" + quote("文件标题")) == []
    assert env.ids("", "unsubscribed") == ["102", "101", "100"]  # 按对外大小，不按目录字节
    assert env.data("/api/stats")["total"]["size"] == 50 + plain["size"] + 999999


def test_filters_apply_to_each_column_total(populated):
    d = populated.data("/api/wallpapers?wallpaper_type=web")
    assert d["subscribed"]["total"] == 0 and d["unsubscribed"]["total"] == 1


# ---------------------------------------------------------------- 分页
@pytest.fixture
def many(env):
    for i in range(1, 56):  # 55 个未订阅壁纸,大小各不相同
        make_wallpaper(env.content, f"{9000 + i}", None, {"f": 1000 + i})
    env.start()
    return env


def col(env, query):
    return env.data("/api/wallpapers?" + query)["unsubscribed"]


@pytest.mark.parametrize("size,expected", [("10", 10), ("20", 20), ("50", 50), ("7", 20), ("-5", 20),
                                           ("100", 20), ("abc", 20), ("", 20)])
def test_page_size_values(many, size, expected):
    c = col(many, f"page_size={size}")
    assert c["page_size"] == expected and len(c["wallpapers"]) == min(expected, 55)


def test_default_page_size_is_20(many):
    c = col(many, "")
    assert c["page_size"] == 20 and c["total_pages"] == 3 and c["total"] == 55


def test_page_size_zero_returns_everything_on_page_one(many):
    c = col(many, "page_size=0&unsubscribed_page=3")
    assert (c["page"], c["total_pages"], c["page_size"], len(c["wallpapers"])) == (1, 1, 0, 55)


def test_page_clamping_and_invalid_pages(many):
    assert col(many, "page_size=10&unsubscribed_page=999")["page"] == 6
    assert len(col(many, "page_size=10&unsubscribed_page=6")["wallpapers"]) == 5
    for bad in ("0", "-3", "abc", ""):
        assert col(many, f"page_size=10&unsubscribed_page={bad}")["page"] == 1


def test_legacy_page_applies_to_both_columns_and_is_overridden(many):
    d = many.data("/api/wallpapers?page_size=10&page=2")
    assert d["unsubscribed"]["page"] == 2 and d["subscribed"]["page"] == 1  # 已订阅栏为空,夹到第 1 页
    d = many.data("/api/wallpapers?page_size=10&page=2&unsubscribed_page=4")
    assert d["unsubscribed"]["page"] == 4


def test_empty_column_reports_page_one_of_one(populated):
    d = populated.data("/api/wallpapers?wallpaper_type=nonexistent&subscribed_page=5")
    for c in d.values():
        assert (c["total"], c["page"], c["total_pages"], c["wallpapers"]) == (0, 1, 1, [])


def test_columns_paginate_independently(many):
    write_subs(many.userdata, "1", [("9055", "1", "0"), ("9054", "1", "0"), ("9053", "1", "0")])
    many.start()  # 重新创建应用以清掉订阅缓存
    d = many.data("/api/wallpapers?page_size=10&subscribed_page=1&unsubscribed_page=2")
    assert d["subscribed"]["total"] == 3 and d["subscribed"]["page"] == 1
    assert d["unsubscribed"]["total"] == 52 and d["unsubscribed"]["page"] == 2


def test_pages_partition_a_column_in_size_order(many):
    seen = []
    for p in range(1, 7):
        seen += col(many, f"page_size=10&unsubscribed_page={p}")["wallpapers"]
    assert len({w["id"] for w in seen}) == 55
    sizes = [w["size"] for w in seen]
    assert sizes == sorted(sizes, reverse=True)


def test_disk_changes_show_up_despite_cache(populated):
    assert item(populated, "100004")["title"] == "ID: 100004"
    before = item(populated, "100004")["size"]
    folder = populated.content / "100004"
    (folder / "project.json").write_text('{"title": "Renamed"}', encoding="utf-8")
    (folder / "extra.bin").write_bytes(b"x" * 700)
    w = item(populated, "100004")
    assert w["title"] == "Renamed"
    assert w["size"] == before + 700 + len('{"title": "Renamed"}')
    assert "100004" in all_ids(populated, "&search=renamed")


def test_malformed_requests_never_return_500(populated):
    for q in ("page_size=abc&page=xyz", "subscribed_page=%00", "page_size=9999999999999999999999",
              "unsubscribed_page=1e9", "user=%E4%BD%A0%E5%A5%BD"):
        assert populated.get("/api/wallpapers?" + q).status_code == 200
