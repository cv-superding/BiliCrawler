"""缺口 3 / 5 回归：Retry-After 边界值、明确停止的异常传播与终态。

覆盖：
- 3600 / 3601、309+ 位、超过整数转换位数限制、大量前导零、缺失/非法/HTTP-date；
- 巨值不得真实等待、不得再次发请求；
- RetryAfterTooLongError 不被 ThrottleError 分支或通用 catch 吞掉；
- 从合成响应头贯穿 HTTPClient → crawler → task_manager 终态，原因保留。
"""

from __future__ import annotations

import email.utils
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bili_crawler.config.settings import Settings
from bili_crawler.crawlers.comment import CommentCrawler
from bili_crawler.utils.anti_crawl import MAX_RETRY_AFTER_SECONDS, parse_retry_after
from bili_crawler.utils.exceptions import (
    RateLimitError,
    RetryAfterTooLongError,
    ThrottleError,
)
from bili_crawler.utils.http import HTTPClient
from bili_crawler.models.task import TaskInfo, TaskStatus
from bili_crawler.web.task_manager import TaskManager

FIXED_NOW = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _deterministic_jitter(monkeypatch):
    monkeypatch.setattr("bili_crawler.utils.anti_crawl.random.uniform", lambda a, b: 0.0)


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class FakeResponse:
    def __init__(self, status_code, headers=None):
        self.status_code = status_code
        self.headers = headers or {}
        self.content = b"{}"
        self.text = "{}"

    def json(self):
        return {}


def make_client(max_retries=2, backoff_base=0.0):
    settings = Settings(
        {
            "http": {
                "timeout": 5,
                "delay_min": 0.0,
                "delay_max": 0.0,
                "max_retries": max_retries,
                "backoff_base": backoff_base,
            },
            "user_agent": {"pool": ["ua"], "rotate": False},
            "cookie": {},
            "export": {},
        }
    )
    client = HTTPClient(settings)
    clock = FakeClock()
    client._monotonic = clock.monotonic
    client._sleep = clock.sleep
    client._utcnow = lambda: FIXED_NOW
    client.rate_limiter.wait = lambda: None
    return client, clock


# ---------- parse_retry_after 边界 ----------
def test_parse_3600_boundary_is_allowed():
    assert parse_retry_after("3600", now=FIXED_NOW) == 3600.0


def test_parse_3601_is_over_budget():
    assert parse_retry_after("3601", now=FIXED_NOW) == math.inf


def test_parse_309_digit_number_is_inf_not_none():
    value = "9" * 309
    assert parse_retry_after(value, now=FIXED_NOW) == math.inf


def test_parse_beyond_int_digit_limit_is_inf_not_none():
    # 远超 sys.get_int_max_str_digits() 的位数，也不得因 OverflowError 降级为 None
    value = "9" * 5000
    assert parse_retry_after(value, now=FIXED_NOW) == math.inf


def test_parse_many_leading_zeros_is_small_value():
    # 大量前导零不得按原串长度误判为巨值
    value = "0" * 500 + "123"
    assert parse_retry_after(value, now=FIXED_NOW) == 123.0


def test_parse_all_zeros_is_zero():
    assert parse_retry_after("0" * 400, now=FIXED_NOW) == 0.0


def test_parse_leading_zero_over_budget_still_inf():
    value = "0" * 100 + "9" * 20
    assert parse_retry_after(value, now=FIXED_NOW) == math.inf


@pytest.mark.parametrize("value", [None, "", "   ", "abc", "-1", "1.5", "1e3"])
def test_parse_invalid_returns_none(value):
    assert parse_retry_after(value, now=FIXED_NOW) is None


def test_parse_http_date_expired_returns_none():
    header = email.utils.format_datetime(
        FIXED_NOW - timedelta(seconds=5), usegmt=True
    )
    assert parse_retry_after(header, now=FIXED_NOW) is None


def test_parse_http_date_future_returns_seconds():
    header = email.utils.format_datetime(
        FIXED_NOW + timedelta(seconds=30), usegmt=True
    )
    assert parse_retry_after(header, now=FIXED_NOW) == pytest.approx(30.0, abs=1.0)


# ---------- HTTPClient：巨值不等待、不再请求 ----------
def test_huge_retry_after_no_wait_no_second_request():
    client, clock = make_client(max_retries=3)
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append(url)
        return FakeResponse(412, {"Retry-After": "9" * 309})

    client.session.request = fake_request
    with pytest.raises(RetryAfterTooLongError):
        client.request("GET", "https://example.invalid/x")
    assert len(calls) == 1
    assert clock.sleeps == []


def test_leading_zero_large_value_does_not_stop():
    """前导零的小值应按正常等待，不得被当成巨值停止。"""
    client, clock = make_client(max_retries=1)
    responses = [FakeResponse(429, {"Retry-After": "0" * 300 + "5"}), FakeResponse(200)]
    client.session.request = lambda *a, **k: responses.pop(0)
    assert client.request("GET", "https://example.invalid/x").status_code == 200
    assert sum(clock.sleeps) >= 5.0


# ---------- 异常层级：不得被 ThrottleError 分支接住 ----------
def test_retry_after_too_long_is_not_throttle_error():
    assert not issubclass(RetryAfterTooLongError, ThrottleError)
    assert issubclass(RetryAfterTooLongError, RateLimitError)


def test_comment_crawler_propagates_retry_after_too_long():
    class HTTP:
        settings = Settings({"http": {}, "cookie": {}, "user_agent": {}, "export": {}})

        def get_json(self, *a, **k):
            raise RetryAfterTooLongError("超过安全上限")

    crawler = CommentCrawler(HTTP(), None)
    with pytest.raises(RetryAfterTooLongError):
        crawler._get_json_with_cooldown("https://x", {}, False, "评论第 1 页")


def test_comment_crawler_does_not_retry_on_too_long():
    calls = []

    class HTTP:
        settings = Settings({"http": {}, "cookie": {}, "user_agent": {}, "export": {}})

        def get_json(self, *a, **k):
            calls.append(1)
            raise RetryAfterTooLongError("超过安全上限")

    crawler = CommentCrawler(HTTP(), None)
    with pytest.raises(RetryAfterTooLongError):
        crawler._get_json_with_cooldown("https://x", {}, False, "评论第 1 页")
    assert len(calls) == 1


# ---------- 联合反例：合成响应头贯穿到 task_manager 终态 ----------
def test_huge_retry_after_reaches_task_manager_failed_state(tmp_path):
    settings = Settings(
        {
            "export": {
                "output_dir": str(tmp_path / "exports"),
                "raw_dir": str(tmp_path / "results"),
                "state_dir": str(tmp_path / "state"),
            },
            "http": {
                "delay_min": 0.0,
                "delay_max": 0.0,
                "max_retries": 2,
                "backoff_base": 0.0,
            },
            "user_agent": {"pool": ["ua"], "rotate": False},
            "cookie": {},
        }
    )
    tm = TaskManager(settings)
    task = TaskInfo(task_id="abc123def456", kind="comment", platform="bilibili")
    tm._register(task)

    # 用真实 HTTPClient，但注入合成响应：首次即 412 + 309 位 Retry-After
    calls = []

    def install(client):
        def fake_request(method, url, **kwargs):
            calls.append(url)
            return FakeResponse(412, {"Retry-After": "9" * 309})

        client.session.request = fake_request
        clock = FakeClock()
        client._monotonic = clock.monotonic
        client._sleep = clock.sleep
        client._utcnow = lambda: FIXED_NOW
        client.rate_limiter.wait = lambda: None
        return client

    # _run_single 内部延迟 `from ..utils.http import HTTPClient`，
    # 因此必须替换 http 模块上的类本身。
    import bili_crawler.utils.http as http_mod

    real_client_cls = http_mod.HTTPClient

    class Wrapped(real_client_cls):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            install(self)

    http_mod.HTTPClient = Wrapped
    try:
        # 评论采集第一步请求 view 接口即触发风控响应
        tm._run_single(task, "BV1xx411c7mD", "comment", "bilibili")
    finally:
        http_mod.HTTPClient = real_client_cls

    assert task.status == TaskStatus.FAILED.value
    assert "安全上限" in task.error
    assert len(calls) == 1, "巨值 Retry-After 不得触发重试请求"
