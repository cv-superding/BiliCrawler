"""原子写回归：``atomic_write_text`` 与 TaskManager 的持久化路径。

覆盖：
- 并发读永远看到完整旧版或完整新版；
- 并发写不截断、不共享临时名（last-writer-wins）；
- 目标存在 / 不存在；
- 序列化 / 写入 / 关闭 / replace 失败注入后旧目标完整、临时文件被清理；
- 权限不被意外放宽。
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bili_crawler.config.settings import Settings
from bili_crawler.utils import atomic_io
from bili_crawler.utils.atomic_io import atomic_write_text
from bili_crawler.web.task_manager import TaskManager


def _leftover_tmp(directory):
    return [n for n in os.listdir(directory) if n.endswith(".tmp")]


def test_write_new_file(tmp_path):
    target = tmp_path / "a.json"
    atomic_write_text(str(target), '{"x": 1}')
    assert target.read_text(encoding="utf-8") == '{"x": 1}'
    assert _leftover_tmp(str(tmp_path)) == []


def test_write_replaces_existing(tmp_path):
    target = tmp_path / "a.json"
    target.write_text("old", encoding="utf-8")
    atomic_write_text(str(target), "new")
    assert target.read_text(encoding="utf-8") == "new"
    assert _leftover_tmp(str(tmp_path)) == []


def test_concurrent_readers_see_complete_versions(tmp_path):
    target = tmp_path / "a.json"
    old = json.dumps({"v": "old", "pad": "x" * 20_000})
    new = json.dumps({"v": "new", "pad": "y" * 20_000})
    target.write_text(old, encoding="utf-8")

    stop = threading.Event()
    errors = []
    reads = []

    def reader():
        while not stop.is_set():
            try:
                with open(target, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except PermissionError:
                # Windows 下写入方 replace 期间可能短暂无法打开；不是读到半文件
                time.sleep(0.001)
                continue
            except Exception as exc:  # 读到半文件即为失败
                errors.append(repr(exc))
                return
            reads.append(data.get("v"))
            if data.get("v") not in ("old", "new"):
                errors.append(f"unexpected version {data.get('v')!r}")
                return
            time.sleep(0.001)

    threads = [threading.Thread(target=reader) for _ in range(2)]
    for t in threads:
        t.start()
    for i in range(20):
        atomic_write_text(str(target), new if i % 2 else old)
    stop.set()
    for t in threads:
        t.join(timeout=10)
    assert errors == []
    assert set(reads) <= {"old", "new"}
    assert _leftover_tmp(str(tmp_path)) == []


def test_concurrent_writers_last_writer_wins(tmp_path):
    target = tmp_path / "a.json"
    payloads = [json.dumps({"writer": i, "pad": "z" * 50_000}) for i in range(8)]
    results = []

    def writer(p):
        atomic_write_text(str(target), p)
        results.append(p)

    threads = [threading.Thread(target=writer, args=(p,)) for p in payloads]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    final = json.loads(target.read_text(encoding="utf-8"))
    # 最终内容必须是某个完整写入，且不残留临时文件
    assert json.dumps(final, ensure_ascii=False) in [
        json.dumps(json.loads(p), ensure_ascii=False) for p in results
    ]
    assert _leftover_tmp(str(tmp_path)) == []


def test_replace_failure_keeps_old_target(tmp_path, monkeypatch):
    """注入 os.replace 失败：旧目标必须完整保留，临时文件被清理。"""
    target = tmp_path / "a.json"
    target.write_text("OLD", encoding="utf-8")

    def failing_replace(src, dst):
        raise OSError("replace failed")

    monkeypatch.setattr(atomic_io.os, "replace", failing_replace)
    with pytest.raises(OSError, match="replace failed"):
        atomic_write_text(str(target), "NEW")
    assert target.read_text(encoding="utf-8") == "OLD"
    assert _leftover_tmp(str(tmp_path)) == []


def test_close_failure_keeps_old_target(tmp_path, monkeypatch):
    target = tmp_path / "a.json"
    target.write_text("OLD", encoding="utf-8")

    class BoomFile:
        def __init__(self, fh):
            self._fh = fh

        def write(self, data):
            self._fh.write(data)

        def flush(self):
            self._fh.flush()

        def fileno(self):
            return self._fh.fileno()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            self._fh.close()
            raise OSError("close failed")

    real_fdopen = os.fdopen
    monkeypatch.setattr(
        atomic_io.os, "fdopen", lambda fd, *a, **k: BoomFile(real_fdopen(fd, *a, **k))
    )
    with pytest.raises(OSError):
        atomic_write_text(str(target), "NEW")
    monkeypatch.setattr(atomic_io.os, "fdopen", real_fdopen)
    assert target.read_text(encoding="utf-8") == "OLD"
    assert _leftover_tmp(str(tmp_path)) == []


def test_write_failure_keeps_old_target(tmp_path, monkeypatch):
    """注入文件写入失败：旧目标完整保留，临时文件被清理。"""
    target = tmp_path / "a.json"
    target.write_text("OLD", encoding="utf-8")

    class FailingWrite:
        def __init__(self, fh):
            self._fh = fh

        def write(self, data):
            raise OSError("disk full")

        def flush(self):
            self._fh.flush()

        def fileno(self):
            return self._fh.fileno()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            self._fh.close()
            return False

    real_fdopen = os.fdopen
    monkeypatch.setattr(
        atomic_io.os,
        "fdopen",
        lambda fd, *a, **k: FailingWrite(real_fdopen(fd, *a, **k)),
    )
    with pytest.raises(OSError):
        atomic_write_text(str(target), "NEW")
    monkeypatch.setattr(atomic_io.os, "fdopen", real_fdopen)
    assert target.read_text(encoding="utf-8") == "OLD"
    assert _leftover_tmp(str(tmp_path)) == []


def test_mkstemp_failure_leaves_no_target(tmp_path, monkeypatch):
    target = tmp_path / "a.json"

    def boom(*_a, **_k):
        raise OSError("cannot create temp")

    monkeypatch.setattr(atomic_io.tempfile, "mkstemp", boom)
    with pytest.raises(OSError):
        atomic_write_text(str(target), "NEW")
    assert not target.exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows 不保留 POSIX 权限位")
def test_mode_preserved(tmp_path):
    target = tmp_path / "a.json"
    target.write_text("old", encoding="utf-8")
    os.chmod(target, 0o640)
    atomic_write_text(str(target), "new")
    assert (os.stat(target).st_mode & 0o777) == 0o640


@pytest.mark.skipif(os.name == "nt", reason="Windows 不保留 POSIX 权限位")
def test_new_file_not_world_writable(tmp_path):
    target = tmp_path / "a.json"
    atomic_write_text(str(target), "x")
    mode = os.stat(target).st_mode & 0o777
    assert mode & 0o002 == 0, f"权限被意外放宽: {oct(mode)}"


# ---------- TaskManager 持久化 ----------
def _tm(tmp_path):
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
    return TaskManager(settings)


def test_persist_is_atomic_and_reloadable(tmp_path):
    tm = _tm(tmp_path)
    state_file = tmp_path / "state" / "tasks.json"
    tm._persist()
    assert json.loads(state_file.read_text(encoding="utf-8")) == []
    assert _leftover_tmp(str(state_file.parent)) == []


def test_persist_serialization_failure_keeps_old_snapshot(tmp_path):
    tm = _tm(tmp_path)
    tm._persist()
    state_file = tmp_path / "state" / "tasks.json"
    before = state_file.read_text(encoding="utf-8")

    class Unserializable:
        def to_dict(self):
            return {"task_id": "bad000000001", "payload": {1, 2, 3}}  # set 不可 JSON 序列化

    tm.tasks["bad000000001"] = Unserializable()  # type: ignore[assignment]
    tm._persist()  # 内部捕获 TypeError，不应抛出
    assert state_file.read_text(encoding="utf-8") == before
    assert _leftover_tmp(str(state_file.parent)) == []


def test_load_persisted_rejects_bad_structure(tmp_path):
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
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "tasks.json").write_text(
        json.dumps(
            [
                "not-a-dict",
                {"task_id": "../evil"},
                {"task_id": "good00000001", "logs": "oops"},
                {"task_id": "good00000002", "kind": "comment", "status": "completed"},
            ]
        ),
        encoding="utf-8",
    )
    tm = TaskManager(settings)
    assert list(tm.tasks) == ["good00000002"]


def test_load_persisted_non_list_top_level(tmp_path):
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
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "tasks.json").write_text('{"not": "a list"}', encoding="utf-8")
    tm = TaskManager(settings)
    assert tm.tasks == {}
