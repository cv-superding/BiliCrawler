"""反爬策略基础组件。

包含三块可复用能力：
- :class:`RateLimiter`   请求频率自适应限速（被限流时自动放宽延迟区间）
- :class:`UserAgentPool` 随机 User-Agent 池轮换
- :class:`RetryPolicy`   指数退避重试策略（配合 HTTP 412/429 使用）
"""

from __future__ import annotations

import email.utils
import math
import random
import re
import threading
import time
from datetime import datetime, timezone
from typing import Optional

#: Retry-After 秒数形式仅允许 ASCII 数字（``str.isdigit`` 会接受全角等变体）
_ASCII_DIGITS_RE = re.compile(r"[0-9]+")

# 内置默认 User-Agent 池（覆盖主流桌面 / 移动浏览器，低版本号以避免被识别为爬虫）
DEFAULT_UA_POOL: list[str] = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36 Edg/119.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
]


class RateLimiter:
    """请求频率自适应限速器。

    每次请求前调用 :meth:`wait` 在 ``[min_delay, max_delay]`` 区间内随机休眠。
    当检测到被限流时调用 :meth:`adapt` 放宽区间；平稳时缓慢回落，但**不会低于
    构造时配置的初始区间**（用户的 ``delay_min`` / ``delay_max`` 是硬下限）。
    """

    def __init__(self, min_delay: float = 0.5, max_delay: float = 1.5):
        lo, hi = float(min_delay), float(max_delay)
        if lo > hi:
            lo, hi = hi, lo
        self.min_delay = lo
        self.max_delay = hi
        # 规范化后的配置下限：成功回落时不得低于此值
        self._floor_min = lo
        self._floor_max = hi
        self._lock = threading.Lock()

    def wait(self) -> None:
        """按当前区间随机休眠，模拟人工浏览节奏。"""
        with self._lock:
            lo, hi = self.min_delay, self.max_delay
        # 区间可能在另一线程被放大，确保 lo <= hi
        if lo > hi:
            lo, hi = hi, lo
        time.sleep(random.uniform(lo, hi))

    def adapt(self, hit_limit: bool) -> None:
        """根据是否触发限流动态调整延迟区间。

        Args:
            hit_limit: True 表示刚被限流，应拉长延迟；False 表示请求顺利，缓慢回落
                至配置下限（不会更快的静默漂移）。
        """
        with self._lock:
            if hit_limit:
                # 放大但绝不因硬上限反而降到配置下限以下（例如配置 8s 时上限 5s）
                self.min_delay = max(
                    self._floor_min, min(self.min_delay * 1.5, 5.0)
                )
                self.max_delay = max(
                    self._floor_max, min(self.max_delay * 1.5, 10.0)
                )
            else:
                self.min_delay = max(self.min_delay * 0.95, self._floor_min)
                self.max_delay = max(self.max_delay * 0.95, self._floor_max)
            # 维持 min <= max 不变量（配置本身可能被规范化过）
            if self.min_delay > self.max_delay:
                self.min_delay, self.max_delay = self.max_delay, self.min_delay


class UserAgentPool:
    """User-Agent 池，支持顺序轮换或随机取值。"""

    def __init__(self, custom_pool: list[str] | None = None, rotate: bool = True):
        self.rotate = rotate
        self.pool = list(custom_pool) if custom_pool else list(DEFAULT_UA_POOL)
        if not self.pool:
            self.pool = list(DEFAULT_UA_POOL)
        self._idx = 0
        self._lock = threading.Lock()

    def next(self) -> str:
        """返回下一个 UA（顺序轮换）；未开启轮换则固定返回首个。"""
        with self._lock:
            if not self.rotate or len(self.pool) == 1:
                return self.pool[0]
            ua = self.pool[self._idx % len(self.pool)]
            self._idx += 1
        return ua

    def random(self) -> str:
        """从池中随机返回一个 UA。"""
        return random.choice(self.pool)


class RetryPolicy:
    """指数退避重试策略。第 n 次重试休眠 ≈ base * 2^n + 抖动。"""

    def __init__(self, max_retries: int = 3, backoff_base: float = 1.0):
        self.max_retries = int(max_retries)
        self.backoff_base = float(backoff_base)

    def delay_for(self, attempt: int) -> float:
        """计算第 ``attempt`` 次重试的退避秒数（不含服务器要求的等待）。"""
        return self.backoff_base * (2 ** attempt) + random.uniform(0, 0.5)

    def sleep(self, attempt: int) -> None:
        """在指定重试次数处休眠。

        Args:
            attempt: 当前已发生的重试次数（从 0 开始）。
        """
        time.sleep(self.delay_for(attempt))


#: Retry-After 解析后允许的最大等待（秒）。超出视为服务器要求无法安全满足，
#: 由调用方明确停止，而不是静默截断后提前重试。
MAX_RETRY_AFTER_SECONDS: float = 3600.0


def parse_retry_after(
    value: Optional[str],
    now: Optional[datetime] = None,
    max_seconds: float = MAX_RETRY_AFTER_SECONDS,
) -> Optional[float]:
    """解析 ``Retry-After`` 响应头，返回需要等待的秒数。

    支持两种 HTTP 标准形式：
    - 非负整数秒数（``"120"``）；
    - HTTP-date（IMF-fixdate，如 ``"Wed, 21 Oct 2015 07:28:00 GMT"``）。

    Args:
        value: 响应头原始字符串（可为 ``None``）。
        now: 解析 HTTP-date 时使用的当前 UTC 时间，默认取系统时间（便于测试注入）。
        max_seconds: 可接受的最大等待秒数；超过则返回 ``math.inf`` 表示「过长」。

    Returns:
        ``None``：缺失、空白、非法、负数或已过期（调用方走既有退避）；
        ``float``：合法且非负的等待秒数（可能为 ``math.inf`` 表示超出预算）。
    """
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None

    # 1) 秒数形式：仅接受 ASCII 纯数字（拒绝 "1.5" / "+1" / "1e3" / 全角数字等）
    if _ASCII_DIGITS_RE.fullmatch(text):
        # 先按「有效数字位数」比较量级，避免对超长字符串调用 int()：
        # - 大量前导零（如 "000...123"）必须先剥离，不能按原串长度判为巨值；
        # - 309 位以上数字转 float/int 会 OverflowError 或触发 Python 的
        #   整数转换位数限制，这里在转换前就有界地判定为超预算。
        digits = text.lstrip("0")
        if not digits:
            return 0.0
        max_digits = len(str(int(max_seconds))) if max_seconds >= 1 else 1
        if len(digits) > max_digits:
            return math.inf
        seconds = float(int(digits))  # 至多 max_digits 位，转换安全
        if seconds > max_seconds:
            return math.inf
        return seconds

    # 2) HTTP-date 形式
    try:
        parsed = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        # HTTP-date 应带 GMT；无时区按 UTC 解释
        parsed = parsed.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    try:
        delta = (parsed - current).total_seconds()
    except (OverflowError, ValueError):
        return None
    if delta <= 0:
        # 已过期：服务器并未要求额外等待，走既有退避
        return None
    if delta > max_seconds:
        return math.inf
    return delta
