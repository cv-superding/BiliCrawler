"""缺口 1 回归：records 元素结构非法时不得 500 HTML / 留下半截导出。

覆盖：
- null / 数字 / 字符串 / 数组 元素均返回稳定 JSON 400；
- 合法 dict 记录与合法空列表仍可导出；
- 真实 Flask test_client 的 CSV 与 JSON 边界；
- 合法首条 + 非法后条：不得产生新的半截文件，既有合法导出字节不变。
"""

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
    app.config.update(TESTING=False)  # 关闭测试模式，让未捕获异常走真实 500 路径
    return app, app.config["tm"], out_dir


def _save(tm, records, kind="comment"):
    tm._save_raw(VALID_ID, {"kind": kind, "records": records, "meta": {}})


@pytest.mark.parametrize(
    "records",
    [
        [None],
        [123],
        ["string"],
        [[1, 2]],
        [{"用户名": "合法首条"}, None],
        [{"用户名": "合法首条"}, 42],
    ],
)
@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_invalid_record_elements_return_json_400(env, records, fmt):
    app, tm, out_dir = env
    _save(tm, records)
    resp = app.test_client().get(f"/api/export/{VALID_ID}?format={fmt}")

    assert resp.status_code == 400, (records, fmt, resp.status_code)
    assert resp.is_json and resp.json["ok"] is False
    text = resp.get_data(as_text=True)
    assert "<html" not in text.lower()
    assert "Traceback" not in text
    # 非法数据不得生成任何导出文件
    assert list(out_dir.iterdir()) == []


def test_valid_dict_records_export_csv_and_json(env):
    app, tm, out_dir = env
    _save(tm, [{"用户名": "甲", "评论内容": "中文"}, {"用户名": "乙", "评论内容": "x"}])

    csv_resp = app.test_client().get(f"/api/export/{VALID_ID}?format=csv")
    assert csv_resp.status_code == 200
    assert csv_resp.get_data()[:3] == b"\xef\xbb\xbf"
    assert "甲".encode() in csv_resp.get_data()

    json_resp = app.test_client().get(f"/api/export/{VALID_ID}?format=json")
    assert json_resp.status_code == 200
    assert json_resp.get_data()[:3] == b"\xef\xbb\xbf"
    assert json.loads(json_resp.get_data().decode("utf-8-sig"))[0]["用户名"] == "甲"
    assert (out_dir / f"{VALID_ID}_comment.csv").is_file()
    assert (out_dir / f"{VALID_ID}_comment.json").is_file()


def test_empty_records_export_allowed(env):
    app, tm, _out = env
    _save(tm, [])
    for fmt in ("csv", "json"):
        resp = app.test_client().get(f"/api/export/{VALID_ID}?format={fmt}")
        assert resp.status_code == 200, fmt


def test_valid_first_invalid_later_preserves_existing_export(env):
    """合法首条 + 非法后条：既有合法导出字节不变，且不产生新半截文件。"""
    app, tm, out_dir = env
    # 先导出一份合法结果，记录字节
    _save(tm, [{"用户名": "旧合法数据"}])
    first = app.test_client().get(f"/api/export/{VALID_ID}?format=csv")
    assert first.status_code == 200
    existing = out_dir / f"{VALID_ID}_comment.csv"
    before = existing.read_bytes()

    # 原始数据变为「合法首条 + 非法后条」
    _save(tm, [{"用户名": "新首条"}, None])
    resp = app.test_client().get(f"/api/export/{VALID_ID}?format=csv")
    assert resp.status_code == 400
    assert resp.is_json

    # 既有导出未被破坏，也没有新的临时/半截文件
    assert existing.read_bytes() == before
    names = sorted(p.name for p in out_dir.iterdir())
    assert names == [f"{VALID_ID}_comment.csv"]


def test_batch_sub_invalid_element_returns_json_400(env):
    app, tm, out_dir = env
    tm._save_raw(
        VALID_ID,
        {"kind": "batch", "danmaku": [{"content": "ok"}, None], "comment": [], "meta": {}},
    )
    resp = app.test_client().get(f"/api/export/{VALID_ID}?format=json&sub=danmaku")
    assert resp.status_code == 400
    assert resp.is_json
    assert list(out_dir.iterdir()) == []


def test_batch_empty_sub_still_exportable(env):
    app, tm, _out = env
    tm._save_raw(VALID_ID, {"kind": "batch", "danmaku": [], "comment": [], "meta": {}})
    resp = app.test_client().get(f"/api/export/{VALID_ID}?format=csv&sub=comment")
    assert resp.status_code == 200
