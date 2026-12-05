"""Retry-After 回归：412/429 的等待下限、预算与暂停/取消。

全部使用假响应、假时钟与假休眠，不产生真实 sleep 或网络请求。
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
from bili_crawler.crawlers.base import CrawlHooks
from bili_crawler.utils.anti_crawl import MAX_RETRY_AFTER_SECONDS, parse_retry_after
from bili_crawler.utils.exceptions import CancelledError, RateLimitError, RetryAfterTooLongError
from bili_crawler.utils.http import HTTPClient

FIXED_NOW = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = start
        self.sleeps = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class FakeResponse:
    def __init__(self, status_code, headers=None, payload=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._payload = payload if payload is not None else {}
        self.content = b"{}"
        self.text = "{}"

    def json(self):
        return self._payload


@pytest.fixture(autouse=True)
def _deterministic_jitter(monkeypatch):
    """去掉退避抖动，使断言可精确比较。"""
    monkeypatch.setattr("bili_crawler.utils.anti_crawl.random.uniform", lambda a, b: 0.0)


def make_client(max_retries=3, backoff_base=0.0, hooks=None):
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
    client = HTTPClient(settings, hooks=hooks)
    clock = FakeClock()
    client._monotonic = clock.monotonic
    client._sleep = clock.sleep
    client._utcnow = lambda: FIXED_NOW
    # 限速器本身不应真实 sleep
    client.rate_limiter.wait = lambda: None
    return client, clock


def install_responses(client, responses):
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url))
        if not responses:
            raise AssertionError("请求次数超出预期")
        return responses.pop(0)

    client.session.request = fake_request
    return calls


# ---------- parse_retry_after ----------
@pytest.mark.parametrize(
    "value,expected",
    [
        ("0", 0.0),
        ("5", 5.0),
        (" 7 ", 7.0),
        (None, None),
        ("", None),
        ("   ", None),
        ("-1", None),
        ("1.5", None),
        ("+3", None),
        ("abc", None),
        ("1e3", None),
        ("NaN", None),
    ],
)
def test_parse_seconds_forms(value, expected):
    assert parse_retry_after(value, now=FIXED_NOW) == expected


def test_parse_http_date_future():
    target = FIXED_NOW + timedelta(seconds=30)
    header = email.utils.format_datetime(target, usegmt=True)
    assert parse_retry_after(header, now=FIXED_NOW) == pytest.approx(30.0, abs=1.0)


def test_parse_http_date_expired():
    target = FIXED_NOW - timedelta(seconds=30)
    header = email.utils.format_datetime(target, usegmt=True)
    assert parse_retry_after(header, now=FIXED_NOW) is None


def test_parse_huge_is_inf():
    assert parse_retry_after(str(int(MAX_RETRY_AFTER_SECONDS) + 1), now=FIXED_NOW) == math.inf


def test_parse_huge_http_date_is_inf():
    target = FIXED_NOW + timedelta(seconds=MAX_RETRY_AFTER_SECONDS + 60)
    header = email.utils.format_datetime(target, usegmt=True)
    assert parse_retry_after(header, now=FIXED_NOW) == math.inf


# ---------- HTTPClient 行为 ----------
def test_412_retry_after_is_floor_over_backoff():
    client, clock = make_client(max_retries=2, backoff_base=1.0)
    install_responses(
        client,
        [FakeResponse(412, {"Retry-After": "10"}), FakeResponse(200)],
    )
    resp = client.request("GET", "https://example.invalid/x")
    assert resp.status_code == 200
    assert sum(clock.sleeps) >= 10.0


def test_429_http_date_wait():
    client, clock = make_client(max_retries=2, backoff_base=0.0)
    target = FIXED_NOW + timedelta(seconds=25)
    header = email.utils.format_datetime(target, usegmt=True)
    install_responses(client, [FakeResponse(429, {"Retry-After": header}), FakeResponse(200)])
    assert client.request("GET", "https://example.invalid/x").status_code == 200
    assert sum(clock.sleeps) >= 24.0


def test_server_wait_smaller_than_backoff_uses_backoff():
    client, clock = make_client(max_retries=2, backoff_base=10.0)
    install_responses(client, [FakeResponse(412, {"Retry-After": "1"}), FakeResponse(200)])
    client.request("GET", "https://example.invalid/x")
    assert sum(clock.sleeps) >= 10.0


@pytest.mark.parametrize("header", [None, "", "   ", "abc", "-5", "1.5"])
def test_invalid_or_missing_header_falls_back_to_backoff(header):
    client, clock = make_client(max_retries=1, backoff_base=2.0)
    headers = {} if header is None else {"Retry-After": header}
    install_responses(client, [FakeResponse(412, headers), FakeResponse(200)])
    assert client.request("GET", "https://example.invalid/x").status_code == 200
    assert sum(clock.sleeps) == pytest.approx(2.0)


def test_expired_http_date_falls_back_to_backoff():
    client, clock = make_client(max_retries=1, backoff_base=2.0)
    header = email.utils.format_datetime(FIXED_NOW - timedelta(seconds=10), usegmt=True)
    install_responses(client, [FakeResponse(429, {"Retry-After": header}), FakeResponse(200)])
    client.request("GET", "https://example.invalid/x")
    assert sum(clock.sleeps) == pytest.approx(2.0)


def test_huge_retry_after_stops_without_retry():
    client, clock = make_client(max_retries=3, backoff_base=1.0)
    calls = install_responses(
        client, [FakeResponse(412, {"Retry-After": "999999999"})]
    )
    with pytest.raises(RetryAfterTooLongError):
        client.request("GET", "https://example.invalid/x")
    assert len(calls) == 1
    assert clock.sleeps == []


def test_zero_retries_no_sleep():
    client, clock = make_client(max_retries=0, backoff_base=1.0)
    calls = install_responses(client, [FakeResponse(429, {"Retry-After": "5"})])
    with pytest.raises(RateLimitError):
        client.request("GET", "https://example.invalid/x")
    assert len(calls) == 1
    assert clock.sleeps == []


def test_budget_exhausted_sleeps_only_between_retries():
    client, clock = make_client(max_retries=2, backoff_base=1.0)
    calls = install_responses(
        client,
        [
            FakeResponse(412, {"Retry-After": "3"}),
            FakeResponse(412, {"Retry-After": "3"}),
            FakeResponse(412, {"Retry-After": "3"}),
        ],
    )
    with pytest.raises(RateLimitError):
        client.request("GET", "https://example.invalid/x")
    assert len(calls) == 3
    # 最后一次失败后不再等待
    assert sum(clock.sleeps) == pytest.approx(6.0, abs=0.6)


def test_eventual_success_after_retries():
    client, clock = make_client(max_retries=3, backoff_base=1.0)
    install_responses(
        client,
        [
            FakeResponse(429, {"Retry-After": "2"}),
            FakeResponse(412, {}),
            FakeResponse(200),
        ],
    )
    assert client.request("GET", "https://example.invalid/x").status_code == 200


def test_pause_hook_runs_and_wait_not_shortened():
    pause_calls = []

    def on_pause():
        pause_calls.append(1)

    hooks = CrawlHooks(on_pause=on_pause)
    client, clock = make_client(max_retries=1, backoff_base=0.0, hooks=hooks)
    start = clock.now
    install_responses(client, [FakeResponse(412, {"Retry-After": "5"}), FakeResponse(200)])
    client.request("GET", "https://example.invalid/x")
    assert pause_calls, "等待期间必须调用暂停钩子"
    assert clock.now - start >= 5.0, "暂停恢复后不得早于截止时间"


def test_pause_consumes_time_but_deadline_still_respected():
    """暂停期间流逝的时间计入等待；恢复后不得提前于截止时间。"""
    client, clock = make_client(max_retries=1, backoff_base=0.0)

    def on_pause():
        # 模拟一次暂停持续 2 秒（恢复时已过去 2 秒）
        clock.now += 2.0

    client.hooks = CrawlHooks(on_pause=on_pause)
    start = clock.now
    install_responses(client, [FakeResponse(429, {"Retry-After": "5"}), FakeResponse(200)])
    client.request("GET", "https://example.invalid/x")
    assert clock.now - start >= 5.0


def test_cancel_during_wait_aborts_retry():
    state = {"cancel": False}

    def should_stop():
        return state["cancel"]

    def on_pause():
        state["cancel"] = True  # 在等待检查点触发取消

    hooks = CrawlHooks(should_stop=should_stop, on_pause=on_pause)
    client, clock = make_client(max_retries=3, backoff_base=0.0, hooks=hooks)
    calls = install_responses(client, [FakeResponse(412, {"Retry-After": "60"})])
    with pytest.raises(CancelledError):
        client.request("GET", "https://example.invalid/x")
    assert len(calls) == 1, "取消后不得重试"
    assert clock.sleeps == []


def test_outbound_socket_is_blocked():
    """conftest 的自动夹具必须让任何意外出站连接立即失败。"""
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError) as excinfo:
            sock.connect(("127.0.0.1", 9))
        assert "测试禁止网络连接" in str(excinfo.value)
    finally:
        sock.close()


def test_cancel_after_wait_before_next_request():
    """等待结束后才置位的取消信号，也必须在发起下一次请求前生效。"""
    state = {"cancel": False}

    class CancelAfterSleep:
        def __init__(self):
            self.now = 1000.0
            self.sleeps = []

        def monotonic(self):
            return self.now

        def sleep(self, seconds):
            self.sleeps.append(seconds)
            self.now += seconds
            state["cancel"] = True  # 等待期间（末尾）触发取消

    client, _ = make_client(max_retries=2, backoff_base=1.0)
    clock = CancelAfterSleep()
    client._monotonic = clock.monotonic
    client._sleep = clock.sleep
    client.hooks = CrawlHooks(should_stop=lambda: state["cancel"])
    calls = install_responses(
        client, [FakeResponse(412, {"Retry-After": "1"}), FakeResponse(200)]
    )
    with pytest.raises(CancelledError):
        client.request("GET", "https://example.invalid/x")
    assert len(calls) == 1, "取消后不得再发起请求"


def test_network_exception_still_retries_with_backoff():
    client, clock = make_client(max_retries=1, backoff_base=2.0)
    import requests

    responses = [
        requests.ConnectionError("boom"),
        FakeResponse(200),
    ]

    def fake_request(method, url, **kwargs):
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    client.session.request = fake_request
    assert client.request("GET", "https://example.invalid/x").status_code == 200
    assert sum(clock.sleeps) == pytest.approx(2.0)
