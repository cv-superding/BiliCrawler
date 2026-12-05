"""JSON 结构校验回归：损坏的原始数据不得导致 500 HTML 或越界副作用。"""

from __future__ import annotations

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bili_crawler.config.settings import Settings
from bili_crawler.web.app import create_app

VALID_ID = "abc123def456"


@pytest.fixture()
def env(tmp_path):
    raw_dir = tmp_path / "results"
    out_dir = tmp_path / "exports"
    state_dir = tmp_path / "state"
    for d in (raw_dir, out_dir, state_dir):
        d.mkdir()
    settings = Settings(
        {
            "export": {
                "output_dir": str(out_dir),
                "raw_dir": str(raw_dir),
                "state_dir": str(state_dir),
            },
            "http": {},
            "user_agent": {},
            "cookie": {},
        }
    )
    app = create_app(settings)
    app.config.update(TESTING=True)
    return app, raw_dir, out_dir


def _write_raw(raw_dir, content: str):
    (raw_dir / f"{VALID_ID}.json").write_text(content, encoding="utf-8")


@pytest.mark.parametrize(
    "content",
    [
        "[]",                                   # 顶层非对象
        '"string"',
        "42",
        "null",
        '{"kind": "comment"}',                  # 缺 records
        '{"kind": "comment", "records": {}}',   # records 类型错误
        '{"kind": "batch", "danmaku": {}}',     # 嵌套类型错误
        '{"kind": "unknown", "records": []}',   # kind 非法
        '{"kind": "comment", "records": [',     # 截断
        "not json at all",                      # 非法 JSON
        "",                                     # 空文件
    ],
)
def test_bad_raw_returns_json_400(env, content):
    app, raw_dir, out_dir = env
    _write_raw(raw_dir, content)
    resp = app.test_client().get(f"/api/export/{VALID_ID}?format=json")
    assert resp.status_code == 400, (content, resp.status_code)
    assert resp.is_json and resp.json["ok"] is False
    text = resp.get_data(as_text=True)
    assert "Traceback" not in text
    assert "<html" not in text.lower()
    # 结构非法时不得写出任何文件
    assert list(out_dir.iterdir()) == []


def test_missing_raw_file_returns_json_400(env):
    app, _raw_dir, _out = env
    resp = app.test_client().get(f"/api/export/{VALID_ID}?format=json")
    assert resp.status_code == 400
    assert resp.is_json and resp.json["ok"] is False


def test_get_raw_invalid_returns_none(env):
    app, raw_dir, _out = env
    tm = app.config["tm"]
    _write_raw(raw_dir, "not json")
    assert tm.get_raw(VALID_ID) is None
    assert tm.get_raw("../evil") is None


def test_valid_batch_raw_export(env):
    app, raw_dir, out_dir = env
    _write_raw(
        raw_dir,
        json.dumps(
            {"kind": "batch", "danmaku": [{"content": "x"}], "comment": [], "meta": {}},
            ensure_ascii=False,
        ),
    )
    resp = app.test_client().get(f"/api/export/{VALID_ID}?format=json&sub=danmaku")
    assert resp.status_code == 200
    assert (out_dir / f"{VALID_ID}_danmaku.json").is_file()
