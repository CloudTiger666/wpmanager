"""规格 §2.4、§3.2 中可以在服务端渲染的 HTML 上静态检查的界面契约。

只检查页面结构(元素是否存在、位于哪个标签页);点击行为没有自动化覆盖,见 VERIFICATION.md。
"""
from html.parser import HTMLParser

import pytest


class Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []  # (tag, id)
        self.elements = {}  # id -> 祖先 id 列表
        self.options = {}  # select id -> [(value, text)]
        self._select = None
        self._opt = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.elements[a["id"]] = [i for _, i in self.stack if i]
        if tag in ("section", "div", "nav", "select", "button", "label"):
            self.stack.append((tag, a.get("id")))
        if tag == "select":
            self._select = a.get("id")
            self.options[self._select] = []
        if tag == "option" and self._select:
            self._opt = [a.get("value", ""), ""]
            self.options[self._select].append(self._opt)
        if a.get("data-export"):
            self.elements.setdefault("export:" + a["data-export"], [i for _, i in self.stack if i])

    def handle_endtag(self, tag):
        if tag in ("section", "div", "nav", "select", "button", "label"):
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] == tag:
                    del self.stack[i:]
                    break
        if tag == "select":
            self._select = None
        if tag == "option":
            self._opt = None

    def handle_data(self, data):
        if self._opt is not None:
            self._opt[1] += data


@pytest.fixture
def page(env):
    env.start()
    c = Collector()
    c.feed(env.get("/").get_data(as_text=True))
    return c


def test_bulk_delete_controls_exist_only_in_unsubscribed_pane(page):
    for el in ("select-all", "btn-delete-selected", "btn-delete-all", "grid-unsubscribed"):
        assert "pane-unsubscribed" in page.elements[el]
    assert not any(k in page.elements for k in ("btn-delete-selected", "btn-delete-all") if "pane-subscribed" in page.elements[k])
    assert "pane-subscribed" not in page.elements["select-all"]


def test_export_button_exists_in_both_panes(page):
    assert "pane-subscribed" in page.elements["export:subscribed"]
    assert "pane-unsubscribed" in page.elements["export:unsubscribed"]


def test_filter_dropdowns(page):
    assert [t.strip() for _, t in page.options["type-select"]] == ["全部类型", "场景", "视频", "网页", "未知"]
    assert dict(page.options["type-select"][4:5]) == {"none": "未知"}
    assert [t.strip() for _, t in page.options["rating-select"]] == ["全部分级", "大众级", "家长指导级", "成人级(R-18)", "未分级"]
    assert [v for v, _ in page.options["rating-select"]] == ["", "Everyone", "Questionable", "Mature", "none"]
    assert [t.strip() for _, t in page.options["favorite-select"]] == ["全部", "我的收藏"]
    assert [v for v, _ in page.options["favorite-select"]] == ["", "1"]
    assert page.options["user-select"][0][0] == "all" and page.options["user-select"][0][1].strip() == "所有用户"


def test_header_buttons_and_tabs(page):
    for el in ("btn-theme", "btn-config", "btn-refresh", "badge-subscribed", "badge-unsubscribed", "search-input", "btn-search", "history-menu"):
        assert el in page.elements
