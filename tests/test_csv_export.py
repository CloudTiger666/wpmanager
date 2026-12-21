"""规格 §3.3:CSV 导出。

CSV 由前端(static/js/export.js)用列表接口的数据生成。这里把真实的 API 响应交给
同一份 JS 模块(用 Node 执行),检查最终文件内容;没有 Node 时跳过。
"""
import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from conftest import make_wallpaper, write_subs

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="需要 Node.js 来执行 export.js")
EXPORT_JS = Path(__file__).resolve().parent.parent / "static" / "js" / "export.js"

RUNNER = r"""
const X = require(process.argv[1]);
let raw = ''; process.stdin.on('data', d => raw += d);
process.stdin.on('end', () => {
  const input = JSON.parse(raw);
  const out = {};
  if (input.items) { const csv = X.buildCsv(input.items); out.csv = csv; out.file = Buffer.from(X.BOM + csv, 'utf8').toString('base64'); }
  if (input.query) out.query = X.buildExportQuery(input.query[0], input.query[1]);
  if (input.filename) out.filename = X.filename(input.filename[0], new Date(input.filename[1], input.filename[2], input.filename[3]));
  out.header = X.HEADER; out.mime = X.MIME;
  process.stdout.write(JSON.stringify(out));
});
"""


def run_js(payload):
    proc = subprocess.run([NODE, "-e", RUNNER, str(EXPORT_JS)], input=json.dumps(payload),
                          capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(proc.stdout)


@pytest.fixture
def export_env(env):
    c = env.content
    make_wallpaper(c, "1001", {"title": 'He said "hi", ok', "type": "scene", "contentrating": "Everyone"}, {"a": 2 * 1024 * 1024 - 80})
    make_wallpaper(c, "1002", {"title": "夏日, 海边", "type": "video", "contentrating": "Mature"}, {"a": 512000 - 40})
    make_wallpaper(c, "1003", None, {"a": 300})
    make_wallpaper(c, "1004", {"title": "App", "type": "application", "contentrating": "Questionable"}, {"a": 50})
    make_wallpaper(c, "1005", {"title": "Subscribed one", "type": "web"}, {"a": 10})
    write_subs(env.userdata, "1", [("1005", "1", "0")])
    env.start()
    return env


def export_items(env, kind, search=None, user=None):
    query = run_js({"query": [search, user]})["query"]
    resp = env.get("/api/wallpapers?" + query)
    assert resp.status_code == 200
    return resp.get_json()["data"][kind]["wallpapers"]


def test_header_and_bom_and_mime(export_env):
    items = export_items(export_env, "unsubscribed")
    out = run_js({"items": items})
    assert out["header"] == "ID,标题,类型,年龄分级,大小,状态,路径"
    assert out["csv"].split("\n")[0] == "ID,标题,类型,年龄分级,大小,状态,路径"
    raw = __import__("base64").b64decode(out["file"])
    assert raw[:3] == b"\xef\xbb\xbf" and raw[3:6] != b"\xef\xbb\xbf"
    assert out["mime"] == "text/csv;charset=utf-8;"


def test_rows_fields_quoting_and_order(export_env):
    items = export_items(export_env, "unsubscribed")
    csv = run_js({"items": items})["csv"]
    lines = csv.split("\n")
    root = export_env.content
    assert lines[1:] == [
        f'1001,"He said ""hi"", ok",场景,大众级,2.0 MB,未订阅,"{root / "1001"}"',
        f'1002,"夏日, 海边",视频,成人级(R-18),500.0 KB,未订阅,"{root / "1002"}"',
        f'1003,"ID: 1003",未知,未分级,{items[2]["size_formatted"]},未订阅,"{root / "1003"}"',
        f'1004,"App",未知,家长指导级,{items[3]["size_formatted"]},未订阅,"{root / "1004"}"',
    ]
    # 顺序与 API 一致(大小降序)
    assert [l.split(",")[0] for l in lines[1:]] == [w["id"] for w in items]


def test_no_trailing_newline_and_only_lf_separators(export_env):
    csv = run_js({"items": export_items(export_env, "unsubscribed")})["csv"]
    assert not csv.endswith("\n") and "\r" not in csv


def test_status_column_for_subscribed_export(export_env):
    items = export_items(export_env, "subscribed")
    lines = run_js({"items": items})["csv"].split("\n")
    assert len(lines) == 2 and lines[1].startswith('1005,"Subscribed one",网页,未分级,')
    assert ",已订阅," in lines[1]


def test_export_id_is_unquoted_and_title_and_path_always_quoted(export_env):
    csv = run_js({"items": export_items(export_env, "unsubscribed")})["csv"]
    for line in csv.split("\n")[1:]:
        assert line.split(",")[0].isdigit()
        assert line.split(",", 2)[1].startswith('"')
        assert line.endswith('"')


def test_export_request_carries_search_and_user_but_never_type_or_rating():
    q = parse_qs(run_js({"query": ["alpha beta", "1128121145"]})["query"])
    assert q == {"subscribed_page": ["1"], "unsubscribed_page": ["1"], "page_size": ["0"],
                 "search": ["alpha beta"], "user": ["1128121145"]}
    bare = parse_qs(run_js({"query": ["", "all"]})["query"])
    assert bare == {"subscribed_page": ["1"], "unsubscribed_page": ["1"], "page_size": ["0"]}


def test_export_contains_all_matches_not_just_one_page(env):
    for i in range(30):
        make_wallpaper(env.content, str(2000 + i), {"title": f"w{i}"}, {"a": 100 + i})
    env.start()
    items = export_items(env, "unsubscribed")
    assert len(items) == 30
    assert len(run_js({"items": items})["csv"].split("\n")) == 31


def test_export_search_narrows_but_type_filter_is_not_part_of_export(export_env):
    assert [w["id"] for w in export_items(export_env, "unsubscribed", search="app")] == ["1004"]
    # 类型筛选只影响屏幕列表:导出请求里没有它,所以不受影响
    screen = export_env.data("/api/wallpapers?wallpaper_type=nonexistent")
    assert screen["unsubscribed"]["total"] == 0
    assert len(export_items(export_env, "unsubscribed")) == 4


def test_export_filename_uses_local_date():
    assert run_js({"filename": ["subscribed", 2026, 0, 5]})["filename"] == "wallpapers_subscribed_2026-01-05.csv"
    assert run_js({"filename": ["unsubscribed", 2026, 11, 21]})["filename"] == "wallpapers_unsubscribed_2026-12-21.csv"
