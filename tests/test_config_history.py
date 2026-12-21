"""规格 §4:配置接口、数据目录、搜索历史。"""
import json

from wpmanager import paths
from wpmanager.web import create_app


def make_client(tmp_path, file_config=None):
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    if file_config is not None:
        (data / "config.json").write_text(json.dumps(file_config), encoding="utf-8")
    app = create_app(data_dir=data)
    return app.test_client(), data


def test_get_config_returns_all_keys_with_defaults(tmp_path):
    client, _ = make_client(tmp_path)
    data = client.get("/api/config").get_json()["data"]
    assert data == {
        "steam_library_path": "", "steam_userdata_path": "", "workshop_file": "", "content_path": "",
        "server": {"host": "127.0.0.1", "port": 6789, "debug": True}, "preview": {}, "theme": "light",
        "repkg": {"copy_project": True, "overwrite": False, "no_tex_convert": False,
                  "only_exts": "", "ignore_exts": ""}}


def test_theme_defaults_to_light_and_is_persisted_and_rendered(tmp_path):
    client, data = make_client(tmp_path)
    assert 'data-theme="light"' in client.get("/").get_data(as_text=True)
    assert client.post("/api/config", json={"theme": "dark"}).status_code == 200
    assert json.loads((data / "config.json").read_text(encoding="utf-8"))["theme"] == "dark"
    assert client.get("/api/config").get_json()["data"]["theme"] == "dark"
    assert 'data-theme="dark"' in client.get("/").get_data(as_text=True)


def test_unknown_theme_in_file_falls_back_to_light(tmp_path):
    client, _ = make_client(tmp_path, {"theme": "purple"})
    assert client.get("/api/config").get_json()["data"]["theme"] == "light"


def test_get_config_reads_existing_file(tmp_path):
    client, _ = make_client(tmp_path, {"steam_library_path": "X:\\a", "server": {"port": 6000}})
    data = client.get("/api/config").get_json()["data"]
    assert data["steam_library_path"] == "X:\\a"
    assert data["server"] == {"host": "127.0.0.1", "port": 6000, "debug": True}


def test_post_config_persists_whitelist_only_and_ignores_other_keys(tmp_path):
    client, data = make_client(tmp_path, {"steam_library_path": "old"})
    resp = client.post("/api/config", json={"steam_library_path": "new", "evil": "x", "preview": {"k": 1}})
    assert resp.status_code == 200
    assert resp.get_json() == {"success": True, "message": "配置保存成功"}
    saved = json.loads((data / "config.json").read_text(encoding="utf-8"))
    assert saved["steam_library_path"] == "new" and saved["preview"] == {"k": 1} and "evil" not in saved
    assert "evil" not in client.get("/api/config").get_json()["data"]


def test_post_config_backs_up_previous_file(tmp_path):
    client, data = make_client(tmp_path, {"steam_library_path": "old"})
    client.post("/api/config", json={"steam_library_path": "new"})
    bak = json.loads((data / "config.json.bak").read_text(encoding="utf-8"))
    assert bak == {"steam_library_path": "old"}


def test_post_config_rejects_empty_body(tmp_path):
    client, _ = make_client(tmp_path)
    for kwargs in ({"json": {}}, {"data": ""}, {"data": "not json", "content_type": "application/json"}, {"json": []}):
        resp = client.post("/api/config", **kwargs)
        assert resp.status_code == 400
        assert resp.get_json() == {"success": False, "error": "请求数据为空"}


def test_path_changes_take_effect_on_next_query(tmp_path):
    client, _ = make_client(tmp_path)
    content = tmp_path / "c"
    (content / "5").mkdir(parents=True)
    assert client.get("/api/stats").get_json()["data"]["total"]["count"] == 0
    client.post("/api/config", json={"steam_library_path": str(content)})
    assert client.get("/api/stats").get_json()["data"]["total"]["count"] == 1
    assert client.get("/api/steam-paths").get_json()["data"]["content_path"] == str(content)


def test_server_host_is_accepted_as_is(tmp_path):
    client, _ = make_client(tmp_path)
    client.post("/api/config", json={"server": {"host": "0.0.0.0", "port": 8081, "debug": False}})
    assert client.get("/api/config").get_json()["data"]["server"] == {"host": "0.0.0.0", "port": 8081, "debug": False}


def test_invalid_config_values_are_rejected_with_400(tmp_path):
    client, data = make_client(tmp_path)
    for body in ({"steam_library_path": 5}, {"server": "x"}, {"server": {"port": "abc"}}, {"preview": []},
                 {"theme": "purple"}, {"theme": 1}):
        assert client.post("/api/config", json=body).status_code == 400
    assert not (data / "config.json").exists()


def test_frozen_mode_data_dir_and_first_run_copy(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "config.json").write_text(json.dumps({"steam_library_path": "F:\\default"}), encoding="utf-8")
    appdata = tmp_path / "appdata"
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys._MEIPASS", str(bundle), raising=False)
    monkeypatch.setenv("APPDATA", str(appdata))

    d = paths.prepare_data_dir()
    assert d == appdata / "wpmanager"
    assert json.loads((d / "config.json").read_text(encoding="utf-8"))["steam_library_path"] == "F:\\default"
    # 复制只发生一次:之后以数据目录里的文件为准
    (d / "config.json").write_text(json.dumps({"steam_library_path": "edited"}), encoding="utf-8")
    paths.prepare_data_dir()
    assert json.loads((d / "config.json").read_text(encoding="utf-8"))["steam_library_path"] == "edited"
    assert not (d / "config.json.bak").exists() and not (d / "search_history.json").exists()


# ---------------------------------------------------------------- 搜索历史
def test_history_newest_first_deduplicated_case_sensitive_capped_at_20(tmp_path):
    client, data = make_client(tmp_path)
    assert client.get("/api/search-history").get_json() == {"success": True, "data": []}
    for kw in ("alpha", "beta", "ALPHA"):
        client.post("/api/search-history", json={"keyword": kw})
    assert client.get("/api/search-history").get_json()["data"] == ["ALPHA", "beta", "alpha"]
    resp = client.post("/api/search-history", json={"keyword": "  beta  "})
    assert resp.get_json()["data"] == ["beta", "ALPHA", "alpha"]  # 去空白后与旧项完全相同 -> 移到最前

    for i in range(25):
        client.post("/api/search-history", json={"keyword": f"k{i}"})
    items = client.get("/api/search-history").get_json()["data"]
    assert len(items) == 20 and items[0] == "k24" and items[-1] == "k5"
    assert json.loads((data / "search_history.json").read_text(encoding="utf-8")) == items


def test_history_rejects_blank_keywords_and_can_be_cleared(tmp_path):
    client, _ = make_client(tmp_path)
    for body in ({"keyword": ""}, {"keyword": "   "}, {}, {"keyword": 3}, None):
        resp = client.post("/api/search-history", json=body) if body is not None else client.post("/api/search-history")
        assert resp.status_code == 400
        assert resp.get_json() == {"success": False, "error": "搜索关键词不能为空"}
    client.post("/api/search-history", json={"keyword": "x"})
    assert client.delete("/api/search-history").get_json() == {"success": True, "data": []}
    assert client.get("/api/search-history").get_json()["data"] == []


def test_index_page_is_served(tmp_path):
    client, _ = make_client(tmp_path)
    resp = client.get("/")
    assert resp.status_code == 200 and "壁纸管理器".encode() in resp.data
