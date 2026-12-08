"""路径安全回归：任务 ID 校验、根目录边界，以及真实 Flask 导出路由。

覆盖：
- 合法任务 ID 经 test_client 导出 / 保存成功；
- 恶意 task_id、sub、穿越片段、编码变体、绝对路径 / 驱动器 / UNC、NUL、
  超长、空值、符号链接、跨盘符均被拒绝；
- 越界文件不会被读取或创建；
- 非法请求返回稳定的 JSON（不含 stack trace），不返回 HTML 500。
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
from bili_crawler.utils import paths
from bili_crawler.utils.paths import (
    PathValidationError,
    ensure_within_root,
    is_valid_task_id,
    join_within_root,
    validate_task_id,
)
from bili_crawler.web.app import create_app
from bili_crawler.web.task_manager import TaskManager

VALID_ID = "abc123def456"


# ---------- 单元级：任务 ID ----------
@pytest.mark.parametrize("task_id", ["abc123def456", "A" * 64, "a-b_c", "0"])
def test_valid_task_ids(task_id):
    assert is_valid_task_id(task_id) is True
    assert validate_task_id(task_id) == task_id


@pytest.mark.parametrize(
    "task_id",
    [
        "",
        None,
        123,
        "..",
        "../x",
        "..\\x",
        "/etc/passwd",
        "\\windows\\win.ini",
        "C:\\Windows\\win.ini",
        "C:/Windows/win.ini",
        "\\\\server\\share\\file",
        "a/b",
        "a\\b",
        "a\x00b",
        "a\nb",
        "a\tb",
        "a" * 65,
        "%2e%2e%5csecret",
        "任务",
        "a b",
        "a.b",
    ],
)
def test_invalid_task_ids(task_id):
    assert is_valid_task_id(task_id) is False
    with pytest.raises(PathValidationError):
        validate_task_id(task_id)


# ---------- 单元级：根目录边界 ----------
def test_join_within_root_ok(tmp_path):
    root = str(tmp_path / "exports")
    os.makedirs(root)
    result = join_within_root(root, "abc_comment")
    assert os.path.dirname(result) == os.path.realpath(root)


@pytest.mark.parametrize(
    "parts",
    [
        ("..",),
        ("../x",),
        ("..\\x",),
        ("a/b",),
        ("a\\b",),
        (".",),
        ("",),
        ("C:\\x",),
        ("/abs",),
        ("a\x00b",),
    ],
)
def test_join_within_root_rejects(tmp_path, parts):
    root = str(tmp_path / "exports")
    os.makedirs(root)
    with pytest.raises(PathValidationError):
        join_within_root(root, *parts)


def test_ensure_within_root_rejects_sibling_prefix(tmp_path):
    root = str(tmp_path / "exports")
    sibling = str(tmp_path / "exports_evil")
    os.makedirs(root)
    os.makedirs(sibling)
    # 字符串 startswith 会误判为「在根内」，组件边界判断必须拒绝
    with pytest.raises(PathValidationError):
        ensure_within_root(root, os.path.join(sibling, "x.json"))


def test_ensure_within_root_cross_drive_value_error(tmp_path, monkeypatch):
    root = str(tmp_path / "exports")
    os.makedirs(root)

    def boom(_paths):
        raise ValueError("different drives")

    monkeypatch.setattr(paths.os.path, "commonpath", boom)
    with pytest.raises(PathValidationError):
        ensure_within_root(root, os.path.join(root, "x.json"))


def test_ensure_within_root_symlink_alias(tmp_path):
    root = str(tmp_path / "exports")
    outside = str(tmp_path / "outside")
    os.makedirs(root)
    os.makedirs(outside)
    secret = os.path.join(outside, "secret.json")
    with open(secret, "w", encoding="utf-8") as fh:
        fh.write("{}")
    link = os.path.join(root, "alias")
    try:
        os.symlink(outside, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("当前环境不允许创建符号链接")
    # 通过根内符号链接指向根外目录：realpath 后必须判定越界
    with pytest.raises(PathValidationError):
        ensure_within_root(root, os.path.join(link, "secret.json"))


def test_ensure_within_root_accepts_absolute_inside(tmp_path):
    root = str(tmp_path / "exports")
    os.makedirs(root)
    target = os.path.join(root, "a.json")
    assert ensure_within_root(root, target) == os.path.realpath(target)


# ---------- Flask 路由级 ----------
@pytest.fixture()
def app_env(tmp_path):
    """构造使用临时目录的 Flask app，并暴露 raw/output 目录。"""
    raw_dir = tmp_path / "results"
    out_dir = tmp_path / "exports"
    state_dir = tmp_path / "state"
    raw_dir.mkdir()
    out_dir.mkdir()
    state_dir.mkdir()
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
    return app, app.config["tm"], raw_dir, out_dir


def _save_comment_raw(tm, task_id, records=None):
    records = records if records is not None else [{"评论内容": "中文", "用户名": "甲"}]
    tm._save_raw(task_id, {"kind": "comment", "records": records, "meta": {}})


def test_export_valid_task_json_and_csv(app_env):
    app, tm, _raw, out_dir = app_env
    _save_comment_raw(tm, VALID_ID)
    client = app.test_client()

    resp = client.get(f"/api/export/{VALID_ID}?format=json")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("application/json")
    assert "attachment" in resp.headers["Content-Disposition"]
    body = resp.get_data()
    assert body[:3] == b"\xef\xbb\xbf", "JSON 导出必须保留 UTF-8 BOM"
    assert json.loads(body.decode("utf-8-sig"))[0]["用户名"] == "甲"
    assert (out_dir / f"{VALID_ID}_comment.json").is_file()

    resp = client.get(f"/api/export/{VALID_ID}?format=csv")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("text/csv")
    assert resp.get_data()[:3] == b"\xef\xbb\xbf"


def test_export_batch_sub_validation(app_env):
    app, tm, _raw, _out = app_env
    tm._save_raw(
        VALID_ID,
        {"kind": "batch", "danmaku": [], "comment": [{"用户名": "乙"}], "meta": {}},
    )
    client = app.test_client()

    assert client.get(f"/api/export/{VALID_ID}?format=json&sub=comment").status_code == 200
    for bad_sub in ("../x", "..\\x", "dummy", "", "danmaku/../x", "danmaku\x00"):
        resp = client.get(
            f"/api/export/{VALID_ID}", query_string={"format": "json", "sub": bad_sub}
        )
        assert resp.status_code == 400, bad_sub
        assert resp.is_json and resp.json["ok"] is False
        assert "Traceback" not in resp.get_data(as_text=True)


@pytest.mark.parametrize(
    "segment",
    [
        "..%5Csecret",
        "..%5C..%5Csecret",
        "%252e%252e%255csecret",  # 双重编码：解码一层后仍是非法字符
        "C%3A%5CWindows%5Cwin.ini",
        "C%3A%2FWindows%2Fwin.ini",
        "%5C%5Cserver%5Cshare%5Cfile",
        "a%00b",
        "a%0Ab",
        "a" * 65,
        "abc.def",
    ],
)
def test_export_malicious_task_id_rejected(app_env, segment):
    app, tm, raw_dir, out_dir = app_env
    # 在 raw_dir 的父目录放一个越界文件，证明没有被读取
    outside = raw_dir.parent / "secret.json"
    outside.write_text('{"kind": "comment", "records": [{"leak": true}]}', encoding="utf-8")
    before_raw = sorted(p.name for p in raw_dir.iterdir())
    before_out = sorted(p.name for p in out_dir.iterdir())

    client = app.test_client()
    resp = client.get(f"/api/export/{segment}?format=json")

    # 到达路由则必须是 JSON 400；未匹配路由时 Flask 返回 404（框架行为）
    assert resp.status_code in (400, 404), (segment, resp.status_code)
    if resp.status_code == 400:
        assert resp.is_json and resp.json["ok"] is False
        assert "Traceback" not in resp.get_data(as_text=True)
        assert "secret" not in resp.get_data(as_text=True)
    assert "leak" not in resp.get_data(as_text=True)

    # 边界外文件未被改动，raw/out 目录没有新增文件
    assert outside.read_text(encoding="utf-8").startswith('{"kind"')
    assert sorted(p.name for p in raw_dir.iterdir()) == before_raw
    assert sorted(p.name for p in out_dir.iterdir()) == before_out


def test_export_does_not_follow_result_path_outside_root(app_env):
    """持久化的 result_path 越界时必须忽略，绝不读取根外文件。"""
    app, tm, raw_dir, _out = app_env
    from bili_crawler.models.task import TaskInfo

    outside = raw_dir.parent / "secret.json"
    outside.write_text('{"kind": "comment", "records": [{"leak": true}]}', encoding="utf-8")
    tm._save_raw(VALID_ID, {"kind": "comment", "records": []})
    with tm._lock:
        tm.tasks[VALID_ID] = TaskInfo(task_id=VALID_ID, kind="comment")
        tm.tasks[VALID_ID].result_path = str(outside)

    resp = app.test_client().get(f"/api/export/{VALID_ID}?format=json")
    # 越界候选被跳过，回退到根内的合法文件
    assert resp.status_code == 200
    assert b"leak" not in resp.get_data()


def test_load_raw_ignores_symlink_escape(app_env):
    """result_path 指向根内符号链接、但解析到根外时必须拒绝。"""
    app, tm, raw_dir, _out = app_env
    outside = raw_dir.parent / "outside"
    outside.mkdir()
    secret = outside / "secret.json"
    secret.write_text('{"kind": "comment", "records": [{"leak": true}]}', encoding="utf-8")
    link = raw_dir / "link.json"
    try:
        os.symlink(secret, link)
    except (OSError, NotImplementedError):
        pytest.skip("当前环境不允许创建符号链接")
    from bili_crawler.models.task import TaskInfo

    with tm._lock:
        tm.tasks[VALID_ID] = TaskInfo(task_id=VALID_ID, kind="comment")
        tm.tasks[VALID_ID].result_path = str(link)
    # 根内回退文件不存在 → 未找到，而不是读取根外内容
    resp = app.test_client().get(f"/api/export/{VALID_ID}?format=json")
    assert resp.status_code == 400
    assert b"leak" not in resp.get_data()


def test_raw_path_and_save_reject_bad_id(app_env):
    _app, tm, raw_dir, _out = app_env
    for bad in ("../x", "..\\x", "", "a/b", "a" * 65, None):
        with pytest.raises(PathValidationError):
            tm._raw_path(bad)  # type: ignore[arg-type]
    with pytest.raises(PathValidationError):
        tm._save_raw("../x", {"kind": "comment", "records": []})
    assert list(raw_dir.iterdir()) == []


def test_export_route_does_not_leak_exception_details(app_env, monkeypatch):
    app, tm, _raw, _out = app_env
    _save_comment_raw(tm, VALID_ID)

    def boom(*_a, **_k):
        raise OSError("C:\\very\\secret\\path permission denied")

    monkeypatch.setattr(tm, "export", boom)
    resp = app.test_client().get(f"/api/export/{VALID_ID}?format=json")
    assert resp.status_code == 500
    assert resp.is_json and resp.json["ok"] is False
    text = resp.get_data(as_text=True)
    assert "secret" not in text and "Traceback" not in text
