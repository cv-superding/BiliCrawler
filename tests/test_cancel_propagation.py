"""缺口 2 回归：取消信号必须贯穿各 crawler 到任务管理取消分支。

全部使用合成 response 与 hooks，不启动服务器、不发真实请求。
"""

from __future__ import annotations

import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bili_crawler.config.settings import Settings
from bili_crawler.crawlers.base import CancelledError, CrawlHooks
from bili_crawler.crawlers.batch import BatchCrawler
from bili_crawler.crawlers.comment import CommentCrawler
from bili_crawler.crawlers.danmaku import DanmakuCrawler
from bili_crawler.crawlers.douyin import DouyinCommentCrawler
from bili_crawler.models.task import TaskInfo, TaskStatus
from bili_crawler.utils.exceptions import RetryAfterTooLongError
from bili_crawler.web.task_manager import TaskManager


class CancellingHTTP:
    """第一次请求即置位取消；后续请求计数以证明没有继续请求。"""

    def __init__(self, cancel_after=1, exc=None):
        self.calls = 0
        self.cancel_after = cancel_after
        self.exc = exc or CancelledError("取消")
        self.settings = Settings({"http": {}, "cookie": {}, "user_agent": {}, "export": {}})

    def get_json(self, *a, **k):
        self.calls += 1
        if self.calls >= self.cancel_after:
            raise self.exc
        return {"code": 0, "data": {}}

    def get_bytes(self, *a, **k):
        self.calls += 1
        if self.calls >= self.cancel_after:
            raise self.exc
        return b""

    def request(self, *a, **k):
        self.calls += 1
        if self.calls >= self.cancel_after:
            raise self.exc
        raise AssertionError("不应继续请求")


def test_danmaku_propagates_cancel_from_fetch_by_cid(monkeypatch):
    crawler = DanmakuCrawler(CancellingHTTP(), None)
    monkeypatch.setattr(
        crawler,
        "_get_video_info",
        lambda **k: {"title": "t", "owner": {"name": "a"}, "pages": [
            {"cid": 1, "page": 1, "duration": 10},
            {"cid": 2, "page": 2, "duration": 10},
        ]},
    )
    with pytest.raises(CancelledError):
        crawler.crawl("BV1xx411c7mD")


def test_danmaku_propagates_stop_from_segment(monkeypatch):
    """_fetch_segments 内的通用 catch 不得吞掉明确停止。"""
    crawler = DanmakuCrawler(CancellingHTTP(exc=RetryAfterTooLongError("too long")), None)
    with pytest.raises(RetryAfterTooLongError):
        crawler._fetch_segments(1, "BV1", 1, 3)


def test_danmaku_propagates_cancel_from_incremental(monkeypatch):
    crawler = DanmakuCrawler(CancellingHTTP(), None)
    with pytest.raises(CancelledError):
        crawler._fetch_incremental(1, "BV1", 1, max_seg=5)


def test_douyin_propagates_cancel_from_comment_list(monkeypatch):
    crawler = DouyinCommentCrawler(CancellingHTTP(), None)
    monkeypatch.setattr(crawler, "_get_aweme_detail", lambda _id: ("t", "a"))
    with pytest.raises(CancelledError):
        crawler.crawl("7341234567890123456")


def test_douyin_batch_stops_after_cancel(monkeypatch):
    from bili_crawler.crawlers.douyin import DouyinBatchCrawler

    class FakeCommentCrawler:
        def __init__(self):
            self.calls = 0

        def crawl(self, *a, **k):
            self.calls += 1
            raise CancelledError("取消")

        def _signed_get(self, *a, **k):
            raise AssertionError("不应继续请求")

    batch = DouyinBatchCrawler(CancellingHTTP(), None)
    fake = FakeCommentCrawler()
    batch.comment_crawler = fake
    monkeypatch.setattr(
        batch,
        "_collect_videos",
        lambda *a, **k: [("111", "t1", "a1"), ("222", "t2", "a2")],
    )
    with pytest.raises(CancelledError):
        batch.crawl("https://www.douyin.com/user/MS4wLjABAAAAabc")
    assert fake.calls == 1, "取消后不得继续下一个视频"


def test_batch_crawl_propagates_cancel(monkeypatch):
    class FakeSourceCrawler(BatchCrawler):
        def _resolve_source(self, source_input, source_type):
            return {"type": "space"}

        def _list_videos(self, source):
            return [{"bvid": "BV1"}, {"bvid": "BV2"}]

    crawler = FakeSourceCrawler(CancellingHTTP(), None)
    monkeypatch.setattr(crawler, "_load_state", lambda _k: set())
    monkeypatch.setattr(crawler, "_save_state", lambda *a, **k: None)

    def boom(*a, **k):
        raise CancelledError("取消")

    monkeypatch.setattr(
        "bili_crawler.crawlers.danmaku.DanmakuCrawler.crawl", boom
    )
    with pytest.raises(CancelledError):
        crawler.crawl("space", kinds=("danmaku",), concurrency=1)


def test_task_manager_marks_cancelled_not_completed(tmp_path, monkeypatch):
    """真实任务管理边界：crawl 抛 CancelledError 后状态为 cancelled。"""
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
    tm = TaskManager(settings)
    task = TaskInfo(task_id="abc123def456", kind="comment", platform="bilibili")
    tm._register(task)

    class Crawler:
        def crawl(self, *_a, **_k):
            raise CancelledError("取消")

    monkeypatch.setattr(
        "bili_crawler.web.task_manager.CommentCrawler", lambda *a, **k: Crawler()
    )
    tm._run_single(task, "BV1xx411c7mD", "comment", "bilibili")
    assert task.status == TaskStatus.CANCELLED.value


def test_task_manager_marks_failed_on_retry_after_too_long(tmp_path, monkeypatch):
    """明确停止应落到 failed 并保留可理解原因，而不是 completed。"""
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
    tm = TaskManager(settings)
    task = TaskInfo(task_id="abc123def456", kind="comment", platform="bilibili")
    tm._register(task)

    class Crawler:
        def crawl(self, *_a, **_k):
            raise RetryAfterTooLongError("服务器要求等待超过安全上限")

    monkeypatch.setattr(
        "bili_crawler.web.task_manager.CommentCrawler", lambda *a, **k: Crawler()
    )
    tm._run_single(task, "BV1xx411c7mD", "comment", "bilibili")
    assert task.status == TaskStatus.FAILED.value
    assert "安全上限" in task.error
