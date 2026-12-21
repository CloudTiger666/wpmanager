"""规格 §1:订阅判定。"""
import hashlib

from conftest import make_wallpaper, subs_text, write_manifest, write_subs


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- 用户集合
def test_users_only_those_with_subscription_file_sorted_as_strings(populated):
    users = populated.data("/api/users")
    # 77 没有订阅文件 -> 不算用户;42 文件损坏 -> 算用户且订阅数为 0;按字符串升序
    assert [u["id"] for u in users] == ["1128121145", "42", "720074591"]
    assert all(u["display_name"] == f"用户 {u['id']}" for u in users)


def test_subscription_count_is_active_and_on_disk_only(populated):
    counts = {u["id"]: u["subscription_count"] for u in populated.data("/api/users")}
    # 1128121145: 100001 活跃, 100002 禁用 -> 1
    # 720074591: 100002、100005 活跃, 999999 磁盘上不存在 -> 2
    assert counts == {"1128121145": 1, "42": 0, "720074591": 2}


# ---------------------------------------------------------------- 两栏划分
def test_all_users_view_is_union_of_active_subscriptions(populated):
    assert set(populated.ids(column="subscribed")) == {"100001", "100002", "100005"}
    assert set(populated.ids(column="unsubscribed")) == {"100003", "100004"}


def test_single_user_view_treats_other_users_subscriptions_as_unsubscribed(populated):
    a = "&user=1128121145"
    assert populated.ids(a, "subscribed") == ["100001"]
    # 100002 被用户 720074591 活跃订阅,但在 1128121145 的视图里是未订阅
    assert "100002" in populated.ids(a, "unsubscribed")
    b = "&user=720074591"
    assert set(populated.ids(b, "subscribed")) == {"100002", "100005"}


def test_user_with_corrupt_file_has_zero_subscriptions_but_all_wallpapers_unsubscribed(populated):
    assert populated.ids("&user=42", "subscribed") == []
    assert len(populated.ids("&user=42", "unsubscribed")) == 5
    stats = populated.data("/api/stats?user=42")
    assert stats["total"]["count"] == 5 and stats["subscribed"]["count"] == 0


def test_unknown_user_and_user_without_file_give_empty_columns(populated):
    for uid in ("nobody", "77"):
        d = populated.data(f"/api/wallpapers?page_size=0&user={uid}")
        assert d["subscribed"]["total"] == 0 and d["unsubscribed"]["total"] == 0
        stats = populated.data(f"/api/stats?user={uid}")
        for key in ("total", "subscribed", "unsubscribed"):
            assert stats[key] == {"count": 0, "size": 0, "size_formatted": "0.0 B"}


def test_ids_listed_in_subscription_file_but_missing_on_disk_never_appear(populated):
    all_ids = populated.ids(column="subscribed") + populated.ids(column="unsubscribed")
    assert "999999" not in all_ids
    assert populated.get("/api/wallpapers/999999").status_code == 404


def test_item_subscribed_flag_matches_column(populated):
    d = populated.data("/api/wallpapers?page_size=0")
    assert all(w["subscribed"] for w in d["subscribed"]["wallpapers"])
    assert not any(w["subscribed"] for w in d["unsubscribed"]["wallpapers"])


# ---------------------------------------------------------------- disabled_locally
def test_only_exact_string_1_means_disabled(env):
    make_wallpaper(env.content, "200001", {"title": "t"})
    values = {"200001": "0", "200002": "2", "200003": "true", "200004": "", "200005": None, "200006": "1"}
    for wid in values:
        make_wallpaper(env.content, wid, {"title": wid})
    write_subs(env.userdata, "1", [(w, "1", v) for w, v in values.items()])
    env.start()
    assert set(env.ids(column="subscribed")) == {"200001", "200002", "200003", "200004", "200005"}
    assert env.ids(column="unsubscribed") == ["200006"]


def test_duplicate_id_in_one_file_last_entry_wins(env):
    make_wallpaper(env.content, "300001", {"title": "x"})
    make_wallpaper(env.content, "300002", {"title": "y"})
    write_subs(env.userdata, "1", [("300001", "1", "0"), ("300001", "2", "1"), ("300002", "1", "1"), ("300002", "2", "0")])
    env.start()
    assert env.ids(column="subscribed") == ["300002"]
    assert env.ids(column="unsubscribed") == ["300001"]


def test_wallpaper_disabled_by_every_subscriber_is_unsubscribed_everywhere(env):
    make_wallpaper(env.content, "300003", {"title": "x"})
    write_subs(env.userdata, "1", [("300003", "1", "1")])
    write_subs(env.userdata, "2", [("300003", "1", "1")])
    env.start()
    for view in ("", "&user=1", "&user=2"):
        assert env.ids(view, "subscribed") == []
        assert env.ids(view, "unsubscribed") == ["300003"]


def test_user_a_disabled_user_b_active(env):
    make_wallpaper(env.content, "300004", {"title": "x"})
    write_subs(env.userdata, "A", [("300004", "1", "1")])
    write_subs(env.userdata, "B", [("300004", "1", "0")])
    env.start()
    assert env.ids("", "subscribed") == ["300004"]
    assert env.ids("&user=A", "subscribed") == []
    assert env.ids("&user=B", "subscribed") == ["300004"]


def test_no_subscription_files_means_everything_unsubscribed_in_list_and_stats(env):
    make_wallpaper(env.content, "400001", {"title": "x"}, {"f": 10})
    write_manifest(env.workshop, ["400001"])  # 列表/统计不使用已安装清单
    env.start()
    assert env.ids(column="subscribed") == []
    assert env.ids(column="unsubscribed") == ["400001"]
    stats = env.data("/api/stats")
    assert stats["subscribed"]["count"] == 0 and stats["unsubscribed"]["count"] == 1


# ---------------------------------------------------------------- 统计
def test_stats_totals_and_sizes(populated):
    stats = populated.data("/api/stats")
    assert stats["total"]["count"] == 5
    assert stats["subscribed"]["count"] + stats["unsubscribed"]["count"] == 5
    # 100001(3000)+100002(2000)+100005(100) 加上各自 project.json 的字节数
    assert stats["subscribed"]["size"] > 5100 and stats["unsubscribed"]["size"] > 1500
    assert stats["total"]["size"] == stats["subscribed"]["size"] + stats["unsubscribed"]["size"]
    assert stats["total"]["size_formatted"].endswith(" KB")


def test_stats_total_is_unaffected_by_search(populated):
    # /api/stats 不接受搜索;列表搜索也不应改变磁盘上的总数
    before = populated.data("/api/stats")["total"]["count"]
    populated.data("/api/wallpapers?search=zzz")
    assert populated.data("/api/stats")["total"]["count"] == before == 5


# ---------------------------------------------------------------- 详情
def test_detail_subscription_fields(populated):
    d = populated.data("/api/wallpapers/100002")
    assert d["subscribed"] is True
    assert d["subscribed_by_users"] == 1  # 只有 720074591 活跃
    assert d["total_users"] == 2  # 两个用户的文件里都出现过(含已禁用)
    assert d["confidence"] == "high"
    by_user = {s["user_id"]: s for s in d["subscription_details"]}
    assert set(by_user) == {"1128121145", "720074591"}
    assert by_user["1128121145"] == {
        "user_id": "1128121145", "time_subscribed": "1700000002", "disabled_locally": True, "is_active": False}
    assert by_user["720074591"]["is_active"] is True


def test_detail_missing_time_subscribed_is_unknown(populated):
    d = populated.data("/api/wallpapers/100005")
    assert d["subscription_details"][0]["time_subscribed"] == "Unknown"


def test_detail_of_unsubscribed_wallpaper(populated):
    d = populated.data("/api/wallpapers/100003")
    assert d["subscribed"] is False
    assert (d["subscribed_by_users"], d["total_users"], d["subscription_details"]) == (0, 0, [])


def test_detail_falls_back_to_installed_manifest_only_without_any_subscription_file(env):
    make_wallpaper(env.content, "500001", {"title": "in manifest"})
    make_wallpaper(env.content, "500002", {"title": "not in manifest"})
    write_manifest(env.workshop, ["500001"])
    env.start()
    d1 = env.data("/api/wallpapers/500001")
    assert d1["subscribed"] is True
    assert (d1["subscribed_by_users"], d1["total_users"], d1["subscription_details"]) == (0, 0, [])
    assert env.data("/api/wallpapers/500002")["subscribed"] is False


def test_detail_ignores_manifest_when_a_subscription_file_exists(env):
    make_wallpaper(env.content, "500001", {"title": "in manifest"})
    write_manifest(env.workshop, ["500001"])
    write_subs(env.userdata, "1", [])  # 存在订阅文件,但没人订阅它
    env.start()
    assert env.data("/api/wallpapers/500001")["subscribed"] is False


def test_detail_without_users_and_without_manifest_is_false(env):
    make_wallpaper(env.content, "500003", {"title": "x"})
    env.start()
    assert env.data("/api/wallpapers/500003")["subscribed"] is False


def test_detail_not_found_variants(populated):
    for bad in ("999998", "100001x", "abc", "0100001"):
        resp = populated.get(f"/api/wallpapers/{bad}")
        assert resp.status_code == 404
        assert resp.get_json() == {"success": False, "error": "Wallpaper not found"}


# ---------------------------------------------------------------- 路径与回退
def test_manifest_path_can_be_overridden_by_workshop_file(env, tmp_path):
    make_wallpaper(env.content, "500004", {"title": "x"})
    custom = write_manifest(tmp_path / "elsewhere", ["500004"])
    env.start(workshop_file=str(custom))
    assert env.data("/api/wallpapers/500004")["subscribed"] is True


def test_missing_userdata_directory_means_no_users(env, monkeypatch):
    import wpmanager.steam as steam

    make_wallpaper(env.content, "500005", {"title": "x"})
    # 配置路径不存在会触发自动检测;这里把检测结果固定为“找不到”
    monkeypatch.setattr(steam, "auto_detect_userdata", lambda: None)
    env.start(steam_userdata_path=str(env.root / "does-not-exist"))
    assert env.data("/api/users") == []
    assert env.ids(column="unsubscribed") == ["500005"]


def test_userdata_resolution_rules(env, monkeypatch):
    import wpmanager.steam as steam

    detected = env.root / "detected"
    detected.mkdir()
    monkeypatch.setattr(steam, "auto_detect_userdata", lambda: detected)

    # 1. 配置存在 -> 直接使用,即使里面没有用户也不回退
    env.start()
    p = env.data("/api/steam-paths")
    assert p["configured_userdata_path"] == str(env.userdata)
    assert p["actual_userdata_path"] == str(env.userdata)
    assert p["using_fallback"] is False and p["content_path"] == str(env.content)
    assert env.data("/api/users") == []

    # 2. 配置的路径不存在 -> 自动检测, using_fallback 为 true
    env.start(steam_userdata_path=str(env.root / "nope"))
    p = env.data("/api/steam-paths")
    assert p["actual_userdata_path"] == str(detected) and p["using_fallback"] is True

    # 3. 留空 -> 自动检测, using_fallback 为 false, configured 为 null
    env.start(steam_userdata_path="")
    p = env.data("/api/steam-paths")
    assert p["configured_userdata_path"] is None
    assert p["actual_userdata_path"] == str(detected) and p["using_fallback"] is False

    # 自动检测到的目录照常参与订阅判定
    make_wallpaper(env.content, "600001", {"title": "x"})
    write_subs(detected, "9", [("600001", "1", "0")])
    env.start(steam_userdata_path="")
    assert [u["id"] for u in env.data("/api/users")] == ["9"]
    assert env.ids(column="subscribed") == ["600001"]


# ---------------------------------------------------------------- 缓存
def test_subscription_cache_is_invalidated_by_saving_config(env):
    make_wallpaper(env.content, "700001", {"title": "x"})
    f = write_subs(env.userdata, "1", [("700001", "1", "0")])
    env.start()
    assert env.ids(column="subscribed") == ["700001"]
    f.write_text(subs_text([("700001", "1", "1")]), encoding="utf-8")
    assert env.ids(column="subscribed") == ["700001"]  # 仍是缓存值(30 秒内)
    assert env.client.post("/api/config", json={"preview": {}}).status_code == 200
    assert env.ids(column="subscribed") == []


# ---------------------------------------------------------------- 删除不触碰订阅
def test_deleting_a_subscribed_wallpaper_does_not_touch_steam_data(populated):
    files = list((populated.userdata).rglob("431960_subscriptions.vdf"))
    manifest = write_manifest(populated.workshop, ["100001"])
    before = {f: sha(f) for f in files + [manifest]}

    resp = populated.client.delete("/api/wallpapers/100001")
    assert resp.get_json() == {"success": True, "message": "Wallpaper deleted successfully"}

    assert {f: sha(f) for f in files + [manifest]} == before
    populated.app.extensions["wp_service"].reset_subscription_cache()
    assert "100001" not in populated.ids(column="subscribed")
    assert populated.data("/api/stats")["total"]["count"] == 4
