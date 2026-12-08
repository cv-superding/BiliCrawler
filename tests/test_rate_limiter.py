"""限速器回归：成功自适应不得低于用户配置的初始区间。"""

from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bili_crawler.utils.anti_crawl import RateLimiter


def test_configured_floor_after_many_successes():
    rl = RateLimiter(2.0, 4.0)
    for _ in range(37):
        rl.adapt(False)
    assert rl.min_delay == pytest.approx(2.0)
    assert rl.max_delay == pytest.approx(4.0)
    assert rl.min_delay <= rl.max_delay


def test_more_than_37_successes_still_at_floor():
    rl = RateLimiter(2.0, 4.0)
    for _ in range(200):
        rl.adapt(False)
    assert rl.min_delay >= 2.0
    assert rl.max_delay >= 4.0


def test_failure_then_success_returns_to_floor():
    rl = RateLimiter(2.0, 4.0)
    rl.adapt(True)
    assert rl.min_delay > 2.0 and rl.max_delay > 4.0
    for _ in range(100):
        rl.adapt(False)
    assert rl.min_delay == pytest.approx(2.0)
    assert rl.max_delay == pytest.approx(4.0)
    assert rl.min_delay <= rl.max_delay


def test_min_max_normalized():
    rl = RateLimiter(4.0, 2.0)
    assert rl.min_delay == 2.0
    assert rl.max_delay == 4.0
    for _ in range(10):
        rl.adapt(True)
    assert rl.min_delay <= rl.max_delay


def test_failure_never_drops_below_configured_floor():
    # 配置值高于内部硬上限时，adapt(True) 也不得把区间压到配置以下
    rl = RateLimiter(8.0, 12.0)
    rl.adapt(True)
    assert rl.min_delay >= 8.0
    assert rl.max_delay >= 12.0
    assert rl.min_delay <= rl.max_delay


def test_wait_uses_current_interval(monkeypatch):
    rl = RateLimiter(2.0, 4.0)
    slept = []
    monkeypatch.setattr(
        "bili_crawler.utils.anti_crawl.time.sleep", lambda s: slept.append(s)
    )
    rl.wait()
    assert len(slept) == 1
    assert 2.0 <= slept[0] <= 4.0


def test_wait_interval_after_adapt_stays_within_floor(monkeypatch):
    rl = RateLimiter(2.0, 4.0)
    for _ in range(50):
        rl.adapt(False)
    slept = []
    monkeypatch.setattr(
        "bili_crawler.utils.anti_crawl.time.sleep", lambda s: slept.append(s)
    )
    rl.wait()
    assert 2.0 <= slept[0] <= 4.0
