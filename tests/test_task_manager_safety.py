"""TaskManager 安全回归：purge 删除不得越界，合法任务仍可清理。"""

from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bili_crawler.config.settings import Settings
from bili_crawler.models.task import TaskInfo
from bili_crawler.web.task_manager import TaskManager

VALID_ID = "abc123def456"


@pytest.fixture()
def tm(tmp_path):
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
    return TaskManager(settings), tmp_path


def test_purge_removes_only_own_files(tm):
    manager, tmp_path = tm
    raw = tmp_path / "results" / f"{VALID_ID}.json"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text('{"kind": "comment", "records": []}', encoding="utf-8")
    out = tmp_path / "exports"
    out.mkdir()
    (out / f"{VALID_ID}_comment.json").write_text("[]", encoding="utf-8")
    other = out / f"{VALID_ID}_comment_backup.json"
    other.write_text("keep", encoding="utf-8")
    unrelated = out / "abc123def4567_comment.json"  # 不同 ID 但同前缀
    unrelated.write_text("keep", encoding="utf-8")

    with manager._lock:
        manager.tasks[VALID_ID] = TaskInfo(task_id=VALID_ID, kind="comment")
    assert manager.delete_task(VALID_ID, purge_files=True) is True

    assert not raw.exists()
    assert not (out / f"{VALID_ID}_comment.json").exists()
    assert other.exists(), "同前缀的其它文件不应被删除"
    assert unrelated.exists()


def test_purge_ignores_out_of_root_result_path(tm):
    manager, tmp_path = tm
    outside = tmp_path / "outside.json"
    outside.write_text("secret", encoding="utf-8")
    with manager._lock:
        manager.tasks[VALID_ID] = TaskInfo(task_id=VALID_ID, kind="comment")
        manager.tasks[VALID_ID].result_path = str(outside)

    assert manager.delete_task(VALID_ID, purge_files=True) is True
    assert outside.exists(), "越界文件绝不能被删除"


def test_delete_invalid_id_returns_false(tm):
    manager, _ = tm
    assert manager.delete_task("../evil", purge_files=True) is False
    assert manager.delete_task("a" * 65) is False
