"""解包(RePKG)功能:配置校验、命令拼装、任务管理、HTTP 接口,以及用随程序分发的 RePKG.exe 做一次真实解包。

任务管理的测试用假进程,不依赖 RePKG.exe;最后一组测试才会真正启动它(非 Windows 或缺少 exe 时跳过)。
"""
import queue
import struct
import sys
import threading
import time
from pathlib import Path

import pytest

from conftest import make_wallpaper
from wpmanager import config as cfg
from wpmanager import repkg
from wpmanager.web import create_app

SCENE = {"title": "Alpha Scene", "type": "scene"}


# ---------------------------------------------------------------- 假进程
class FakeProc:
    """stdout 逐行产出;block=True 时一直阻塞到 terminate()。"""

    def __init__(self, cmd, lines=("Done",), code=0, block=False, on_start=None):
        self.cmd = cmd
        self.code = code
        self.terminated = threading.Event()
        self._q: queue.Queue = queue.Queue()
        for ln in lines:
            self._q.put(ln + "\n")
        if not block:
            self._q.put(None)
        if on_start:
            on_start(cmd)
        self.stdout = iter(self._q.get, None)

    def terminate(self):
        self.terminated.set()
        self._q.put(None)

    def kill(self):
        self.terminate()

    def wait(self, timeout=None):
        return -1 if self.terminated.is_set() else self.code


class FakePopen:
    """可调用对象:按顺序为每次启动取一个“剧本”(dict,传给 FakeProc)。"""

    def __init__(self, *scripts):
        self.scripts = list(scripts)
        self.calls = []
        self.procs = []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)
        script = self.scripts.pop(0) if self.scripts else {}
        proc = FakeProc(cmd, **script)
        self.procs.append(proc)
        return proc


def make_extractor(tmp_path, *scripts):
    exe = tmp_path / "RePKG.exe"
    exe.write_bytes(b"")
    popen = FakePopen(*scripts)
    return repkg.ExtractManager(exe=exe, popen=popen), popen


def wait_done(client, job_id="current", timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        data = client.get(f"/api/extract/{job_id}").get_json()["data"]
        if data["status"] != "running":
            return data
        time.sleep(0.01)
    raise AssertionError("任务没有在限定时间内结束")


def post_extract(client, ids, **extra):
    return client.post("/api/extract", json={"ids": ids, **extra})


@pytest.fixture
def ex_env(env, tmp_path):
    """内容目录里有:scene(带 scene.pkg)、scene(无 pkg)、video。"""
    make_wallpaper(env.content, "100", SCENE, {"scene.pkg": 10})
    make_wallpaper(env.content, "200", {"title": "No Pkg", "type": "scene"}, {"a.bin": 1})
    make_wallpaper(env.content, "300", {"title": "Clip", "type": "video"}, {"clip.mp4": 1, "scene.pkg": 1})
    make_wallpaper(env.content, "400", {"title": "Second", "type": "Scene"}, {"scene.pkg": 10})
    return env


def start(ex_env, tmp_path, *scripts, **config):
    extractor, popen = make_extractor(tmp_path, *scripts)
    ex_env.app = create_app(
        config={"steam_library_path": str(ex_env.content), "steam_userdata_path": str(ex_env.userdata), **config},
        data_dir=ex_env.data_dir,
        extractor=extractor,
    )
    ex_env.client = ex_env.app.test_client()
    return ex_env.client, popen, extractor


# ---------------------------------------------------------------- 配置
def test_repkg_config_partial_update_merges_and_validates(env):
    client = env.start()
    assert client.post("/api/config", json={"repkg": {"overwrite": True, "only_exts": " json, png "}}).status_code == 200
    got = client.get("/api/config").get_json()["data"]["repkg"]
    assert got["overwrite"] is True and got["only_exts"] == "json,png"
    assert got["copy_project"] is True  # 没提到的字段保持原值


@pytest.mark.parametrize(
    "bad",
    [
        {"repkg": "x"},
        {"repkg": {"overwrite": "yes"}},
        {"repkg": {"only_exts": "json;calc"}},
        {"repkg": {"ignore_exts": "-o"}},
        {"repkg": {"only_exts": ["a"]}},
    ],
)
def test_repkg_config_rejects_bad_values(env, bad):
    assert env.start().post("/api/config", json=bad).status_code == 400


def test_repkg_config_in_file_with_bad_values_falls_back_to_defaults(tmp_path):
    import json

    data = tmp_path / "data"
    data.mkdir()
    (data / "config.json").write_text(json.dumps({"repkg": {"overwrite": "x"}}), encoding="utf-8")
    got = create_app(data_dir=data).test_client().get("/api/config").get_json()["data"]["repkg"]
    assert got == cfg.DEFAULT_REPKG


# ---------------------------------------------------------------- 页面结构(只检查元素存在,点击行为见 VERIFICATION.md)
def test_extract_ui_elements_exist(env):
    from html.parser import HTMLParser

    ids, attrs = set(), set()

    class P(HTMLParser):
        def handle_starttag(self, tag, a):
            a = dict(a)
            if a.get("id"):
                ids.add(a["id"])
            for k in a:
                if k.startswith("data-extract"):
                    attrs.add((k, a[k]))

    P().feed(env.start().get("/").get_data(as_text=True))
    assert {"btn-extract", "extract-modal", "btn-extract-start", "btn-extract-cancel", "btn-extract-open",
            "extract-log", "extract-items", "extract-outdir"} <= ids
    assert "cfg-extract-out" not in ids and "btn-browse-extract" not in ids
    for kind in ("subscribed", "unsubscribed"):  # 两个标签页都有批量解包入口
        for name in ("enter", "bar", "all", "count", "start", "exit"):
            assert (f"data-extract-{name}", kind) in attrs, (name, kind)


# ---------------------------------------------------------------- 纯函数
def test_repkg_log_bytes_decode_as_system_code_page():
    """无控制台时 RePKG 用系统 ANSI 代码页写中文文件名。这串字节是实测的 GBK「坤歌」。"""
    raw = b"* Extracting: sounds/\xc0\xa4\xb8\xe8.mp3"
    text = raw.decode(repkg.output_encoding(), errors="replace")
    if repkg.output_encoding().lower() in ("cp936", "gbk", "gb2312"):
        assert text == "* Extracting: sounds/坤歌.mp3"
        assert "\ufffd" not in text


def test_build_command_orders_options_and_puts_input_last():
    opts = {"copy_project": True, "overwrite": True, "no_tex_convert": True, "only_exts": "json", "ignore_exts": "tex"}
    cmd = repkg.build_command("RePKG.exe", "in/scene.pkg", "out", opts)
    assert cmd == ["RePKG.exe", "extract", "-c", "--overwrite", "--no-tex-convert", "-e", "json", "-i", "tex",
                   "-o", "out", "in/scene.pkg"]
    assert repkg.build_command("R", "p", "o", {}) == ["R", "extract", "-o", "o", "p"]


# ---------------------------------------------------------------- 接口:请求校验
def test_extract_rejects_bad_requests(ex_env, tmp_path):
    client, popen, _ = start(ex_env, tmp_path)
    for body in ({}, {"ids": []}, {"ids": "100"}, {"ids": [100]}, {"ids": [None]}):
        assert client.post("/api/extract", json=body).status_code == 400, body
    assert client.post("/api/extract", data="not json").status_code == 400
    for bad in ("../100", "100/../..", "abc", "999", "100\\x"):
        assert post_extract(client, [bad]).status_code == 400, bad
    assert popen.calls == []


def test_only_scene_wallpapers_can_be_extracted(ex_env, tmp_path):
    client, popen, _ = start(ex_env, tmp_path)
    resp = post_extract(client, ["100", "300"])  # 300 是视频,哪怕里面有 scene.pkg
    assert resp.status_code == 400 and "300" in resp.get_json()["error"]
    assert popen.calls == []


def test_too_many_ids_rejected(ex_env, tmp_path):
    client, _, _ = start(ex_env, tmp_path)
    assert post_extract(client, [str(i) for i in range(repkg.MAX_IDS + 1)]).status_code == 400


def test_missing_exe_is_a_clear_error(ex_env, tmp_path):
    extractor = repkg.ExtractManager(exe=tmp_path / "nope.exe")
    ex_env.app = create_app(
        config={"steam_library_path": str(ex_env.content), "steam_userdata_path": str(ex_env.userdata)},
        data_dir=ex_env.data_dir,
        extractor=extractor,
    )
    resp = post_extract(ex_env.app.test_client(), ["100"])
    assert resp.status_code == 500 and "RePKG.exe" in resp.get_json()["error"]


def test_bad_options_rejected(ex_env, tmp_path):
    client, popen, _ = start(ex_env, tmp_path)
    assert post_extract(client, ["100"], options={"only_exts": "a b;c"}).status_code == 400
    assert post_extract(client, ["100"], options={"overwrite": 1}).status_code == 400
    assert popen.calls == []


# ---------------------------------------------------------------- 接口:成功路径
def test_extract_single_builds_expected_command_and_reports_ok(ex_env, tmp_path):
    client, popen, _ = start(ex_env, tmp_path, {"lines": ["* Extracting: scene.json", "Done"]})
    resp = post_extract(client, ["100"])
    assert resp.status_code == 200 and resp.get_json()["success"] is True
    job = wait_done(client)
    assert job["status"] == "done" and job["counts"] == {"ok": 1}
    assert job["items"][0]["status"] == "ok" and job["items"][0]["title"] == "Alpha Scene"

    out = ex_env.content / "100" / "extracted"
    assert job["output_dir"] == str(out) and job["items"][0]["dir"] == str(out)
    assert popen.calls == [[
        str(tmp_path / "RePKG.exe"), "extract", "-c", "-o", str(out),
        str(ex_env.content / "100" / "scene.pkg"),
    ]]
    assert out.is_dir()
    assert "* Extracting: scene.json" in job["log"]


def test_options_from_request_override_config_and_output_stays_inside_wallpaper(ex_env, tmp_path):
    client, popen, _ = start(ex_env, tmp_path, repkg={"output_dir": str(tmp_path / "elsewhere"), "overwrite": True})
    post_extract(client, ["100"], options={"copy_project": False, "no_tex_convert": True, "only_exts": "json"})
    wait_done(client)
    cmd = popen.calls[0]
    assert "-c" not in cmd and "--overwrite" in cmd and "--no-tex-convert" in cmd
    assert cmd[cmd.index("-e") + 1] == "json"
    assert cmd[cmd.index("-o") + 1] == str(ex_env.content / "100" / "extracted")


def test_batch_runs_in_order_and_a_failure_does_not_stop_the_rest(ex_env, tmp_path):
    client, popen, _ = start(
        ex_env, tmp_path,
        {"lines": ["boom"], "code": 1},  # 100:失败
        {},                              # 400:成功
    )
    post_extract(client, ["100", "400"])
    job = wait_done(client)
    assert [i["status"] for i in job["items"]] == ["failed", "ok"]
    assert [Path(c[-1]).parent.name for c in popen.calls] == ["100", "400"]
    assert job["counts"] == {"failed": 1, "ok": 1}
    assert job["log"][-1] == "完成:成功 1,失败 1,跳过 0"
    assert "boom" in job["log"]


def test_exit_code_zero_without_done_is_still_a_failure(ex_env, tmp_path):
    """RePKG 对不存在的输入文件也返回 0,只能靠有没有打印 Done 判断。"""
    client, _, _ = start(ex_env, tmp_path, {"lines": ["Input file not found"], "code": 0})
    post_extract(client, ["100"])
    job = wait_done(client)
    assert job["items"][0]["status"] == "failed" and "日志" in job["items"][0]["message"]


def test_wallpaper_without_pkg_is_skipped_without_starting_a_process(ex_env, tmp_path):
    client, popen, _ = start(ex_env, tmp_path)
    post_extract(client, ["200"])
    job = wait_done(client)
    assert job["items"][0]["status"] == "skipped" and popen.calls == []
    assert job["status"] == "done"


def test_duplicate_ids_are_extracted_once(ex_env, tmp_path):
    client, popen, _ = start(ex_env, tmp_path)
    post_extract(client, ["100", "100"])
    wait_done(client)
    assert len(popen.calls) == 1


def test_process_start_failure_is_reported(ex_env, tmp_path):
    def boom(cmd, **kw):
        raise OSError("拒绝访问")

    extractor = repkg.ExtractManager(exe=sys.executable, popen=boom)
    ex_env.app = create_app(
        config={"steam_library_path": str(ex_env.content), "steam_userdata_path": str(ex_env.userdata)},
        data_dir=ex_env.data_dir, extractor=extractor)
    client = ex_env.app.test_client()
    post_extract(client, ["100"])
    job = wait_done(client)
    assert job["items"][0]["status"] == "failed" and "拒绝访问" in job["items"][0]["message"]


def test_extracted_images_are_not_used_as_the_wallpaper_preview(tmp_path):
    from wpmanager.wallpapers import find_preview

    folder = tmp_path / "100"
    (folder / "extracted").mkdir(parents=True)
    (folder / "extracted" / "texture.jpg").write_bytes(b"x")
    assert find_preview(folder) is None
    (folder / "preview.jpg").write_bytes(b"y")
    assert find_preview(folder).name == "preview.jpg"


def test_output_is_the_extracted_folder_inside_each_wallpaper(ex_env, tmp_path):
    make_wallpaper(ex_env.content, "500", {"title": "..\\..\\evil/../x", "type": "scene"}, {"scene.pkg": 1})
    client, popen, _ = start(ex_env, tmp_path)
    post_extract(client, ["100", "500"])
    job = wait_done(client)
    assert [Path(c[c.index("-o") + 1]) for c in popen.calls] == [
        ex_env.content / "100" / "extracted",
        ex_env.content / "500" / "extracted",
    ]
    assert job["output_dir"] == ""  # 多张壁纸没有一个总目录
    assert job["items"][1]["dir"] == str(ex_env.content / "500" / "extracted")


# ---------------------------------------------------------------- 并发/取消/日志
def test_second_job_while_running_is_rejected_with_409(ex_env, tmp_path):
    client, popen, _ = start(ex_env, tmp_path, {"block": True})
    assert post_extract(client, ["100"]).status_code == 200
    resp = post_extract(client, ["400"])
    assert resp.status_code == 409
    client.delete("/api/extract/current")
    wait_done(client)
    assert post_extract(client, ["400"]).status_code == 200  # 结束后可以再开


def test_cancel_terminates_process_and_marks_remaining_items(ex_env, tmp_path):
    client, popen, _ = start(ex_env, tmp_path, {"lines": ["* Extracting: a"], "block": True})
    job_id = post_extract(client, ["100", "400"]).get_json()["data"]["id"]
    # 等第一个进程起来
    end = time.time() + 5
    while not popen.procs and time.time() < end:
        time.sleep(0.01)
    resp = client.delete(f"/api/extract/{job_id}")
    assert resp.status_code == 200
    job = wait_done(client, job_id)
    assert popen.procs[0].terminated.is_set()
    assert job["status"] == "cancelled"
    assert [i["status"] for i in job["items"]] == ["cancelled", "cancelled"]
    assert len(popen.calls) == 1  # 第二个没有启动
    assert any("已取消" in line for line in job["log"])


def test_cancelling_a_finished_job_is_harmless(ex_env, tmp_path):
    client, _, _ = start(ex_env, tmp_path)
    post_extract(client, ["100"])
    wait_done(client)
    resp = client.delete("/api/extract/current")
    assert resp.status_code == 200 and resp.get_json()["data"]["status"] == "done"


def test_unknown_job_is_404(ex_env, tmp_path):
    client, _, _ = start(ex_env, tmp_path)
    assert client.get("/api/extract/current").status_code == 404  # 还没有任何任务
    assert client.get("/api/extract/abc").status_code == 404
    assert client.delete("/api/extract/abc").status_code == 404
    assert client.post("/api/extract/abc/open-output").status_code == 404


def test_log_can_be_read_incrementally(ex_env, tmp_path):
    client, _, _ = start(ex_env, tmp_path, {"lines": ["l1", "l2", "Done"]})
    post_extract(client, ["100"])
    full = wait_done(client)
    assert full["log"][:2] == ["=== [1/1] 100 Alpha Scene ===", "l1"] and full["next"] == len(full["log"])
    part = client.get(f"/api/extract/current?since=2").get_json()["data"]
    assert part["log"] == full["log"][2:] and part["next"] == full["next"]
    assert client.get("/api/extract/current?since=999").get_json()["data"]["log"] == []
    assert client.get("/api/extract/current?since=abc").get_json()["data"]["log"] == full["log"]


def test_log_is_capped_and_offsets_stay_consistent(ex_env, tmp_path, monkeypatch):
    monkeypatch.setattr(repkg, "MAX_LOG_LINES", 10)
    client, _, _ = start(ex_env, tmp_path, {"lines": [f"line {i}" for i in range(50)] + ["Done"]})
    post_extract(client, ["100"])
    job = wait_done(client)
    assert len(job["log"]) == 10 and job["next"] > 10
    assert job["log"][-1].startswith("完成")
    # 用过期的偏移读取时从仍保留的最早一行开始
    again = client.get("/api/extract/current?since=0").get_json()["data"]
    assert again["log"] == job["log"]


def test_only_recent_jobs_are_kept(ex_env, tmp_path, monkeypatch):
    monkeypatch.setattr(repkg, "MAX_JOBS", 2)
    client, _, _ = start(ex_env, tmp_path)
    ids = []
    for _ in range(3):
        ids.append(post_extract(client, ["100"]).get_json()["data"]["id"])
        wait_done(client)
    assert client.get(f"/api/extract/{ids[0]}").status_code == 404
    assert client.get(f"/api/extract/{ids[2]}").status_code == 200


def test_open_output_opens_the_wallpaper_extracted_folder(ex_env, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("wpmanager.web.open_in_file_manager", lambda p: opened.append(p) or True)
    client, _, _ = start(ex_env, tmp_path)
    post_extract(client, ["100"])
    wait_done(client)
    assert client.post("/api/extract/current/open-output").get_json()["success"] is True
    post_extract(client, ["100", "400"])
    wait_done(client)
    assert client.post("/api/extract/current/open-output").status_code == 400
    assert opened == [str(ex_env.content / "100" / "extracted")]


# ---------------------------------------------------------------- 真实 RePKG.exe
def build_pkg(files: dict[str, bytes]) -> bytes:
    """按 PKGV0001 格式手工拼一个 PKG:魔数串、条目数、(名字串、偏移、长度)*N,然后是数据。"""

    def s(text: str) -> bytes:
        raw = text.encode("utf-8")
        return struct.pack("<i", len(raw)) + raw

    header = s("PKGV0001") + struct.pack("<i", len(files))
    offset, body = 0, b""
    for name, data in files.items():
        header += s(name) + struct.pack("<ii", offset, len(data))
        offset += len(data)
        body += data
    return header + body


real = pytest.mark.skipif(
    sys.platform != "win32" or repkg.find_exe() is None, reason="需要 Windows 和 vendor/RePKG.exe"
)


@real
def test_real_repkg_extracts_a_generated_pkg(ex_env):
    pkg = build_pkg({"scene.json": b'{"hello": "world"}', "shaders/a.frag": b"void main(){}"})
    (ex_env.content / "100" / "scene.pkg").write_bytes(pkg)
    ex_env.start()
    client = ex_env.client
    assert post_extract(client, ["100"]).status_code == 200
    job = wait_done(client, timeout=30)
    out = ex_env.content / "100" / "extracted"
    assert job["status"] == "done" and job["items"][0]["status"] == "ok", job["log"]
    assert (out / "scene.json").read_bytes() == b'{"hello": "world"}'
    assert (out / "shaders" / "a.frag").is_file()
    assert (out / "project.json").is_file()  # -c 复制项目文件


@real
def test_real_repkg_ignore_ext_filter_and_corrupt_pkg(ex_env):
    pkg = build_pkg({"scene.json": b"{}", "a.frag": b"x"})
    (ex_env.content / "100" / "scene.pkg").write_bytes(pkg)
    (ex_env.content / "400" / "scene.pkg").write_bytes(b"this is not a pkg at all")
    ex_env.start()
    client = ex_env.client
    post_extract(client, ["100", "400"], options={"ignore_exts": "frag"})
    job = wait_done(client, timeout=30)
    out = ex_env.content / "100" / "extracted"
    assert (out / "scene.json").is_file() and not (out / "a.frag").exists()
    assert job["items"][0]["status"] == "ok"
    assert job["items"][1]["status"] == "failed", job["log"]  # 损坏的包不能被当成成功
