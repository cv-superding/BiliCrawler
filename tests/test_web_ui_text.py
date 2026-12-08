"""Web 界面文案与样式回归：平台切换文案、窄按钮不断字、页面可渲染。

这些用例只读取模板与静态样式（不启动浏览器、不联网）：
- ``/video`` 提供可被脚本整组替换的平台相关文案锚点（输入提示 / 占位 / 字段说明）；
- 抖音态文案不混用 B站 BV/av 示例；
- ``.btn`` 声明 ``white-space: nowrap``，避免导出页窄按钮把「下载 / 删除」拆成两行；
- 四个页面都能由真实 Flask 应用渲染。
"""

from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bili_crawler.config.settings import Settings
from bili_crawler.web.app import create_app

WEB = os.path.join(ROOT, "bili_crawler", "web")


@pytest.fixture()
def client(tmp_path):
    for name in ("exports", "results", "state"):
        (tmp_path / name).mkdir()
    settings = Settings(
        {
            "export": {
                "output_dir": str(tmp_path / "exports"),
                "raw_dir": str(tmp_path / "results"),
                "state_dir": str(tmp_path / "state"),
            },
            "http": {},
            "user_agent": {},
            "cookie": {},
        }
    )
    app = create_app(settings)
    app.config["TESTING"] = True
    return app.test_client()


def test_all_pages_render(client):
    for path in ("/video", "/batch", "/tasks", "/export"):
        resp = client.get(path)
        assert resp.status_code == 200, path
        assert "text/html" in resp.headers["Content-Type"]


def test_video_page_has_platform_text_anchors(client):
    html = client.get("/video").get_data(as_text=True)
    # 平台切换脚本整组替换这些锚点，缺任何一个都会让抖音态残留 B站示例
    for anchor in ('id="pageSub"', 'id="inputHint"', 'id="inputLabel"',
                   'id="fieldIntro"', 'id="fieldList"', 'id="platformHint"'):
        assert anchor in html, anchor
    # B站默认态仍给出 BV 示例
    assert "BV1xx411c7mD" in html


def test_douyin_copy_does_not_use_bv_examples():
    """抖音文案块里不应再出现 B站 BV/av 示例，占位符必须是抖音链接。"""
    with open(os.path.join(WEB, "templates", "video.html"), encoding="utf-8") as fh:
        source = fh.read()
    start = source.index("douyin: {")
    end = source.index("};", start)
    douyin_block = source[start:end]
    assert "BV1xx411c7mD" not in douyin_block
    assert "bilibili.com" not in douyin_block
    assert "douyin.com/video/" in douyin_block
    assert "仅支持评论" in douyin_block


def test_btn_does_not_wrap():
    """导出页窄按钮在窄宽度下不得把两字按钮拆成上下两行。"""
    with open(os.path.join(WEB, "static", "css", "style.css"), encoding="utf-8") as fh:
        css = fh.read()
    start = css.index(".btn {")
    end = css.index("}", start)
    assert "white-space: nowrap" in css[start:end]
