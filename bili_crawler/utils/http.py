"""HTTP 客户端：封装会话管理、反爬策略与 WBI 签名。

对外暴露 ``request`` / ``get_json`` / ``get_bytes`` / ``get_text`` 四个方法。
内置能力：
- 随机 User-Agent 轮换
- 自适应限速（请求前随机休眠）
- HTTP 412/429/5xx 指数退避重试（最多 ``max_retries`` 次）
- 可选代理、可选登录 Cookie
- 对需要签名的接口调用 WBI 签名
"""

from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from typing import Any

import requests

from .anti_crawl import (
    MAX_RETRY_AFTER_SECONDS,
    RateLimiter,
    RetryPolicy,
    UserAgentPool,
    parse_retry_after,
)
from .exceptions import (
    APIError,
    CancelledError,
    NetworkError,
    ParseError,
    RateLimitError,
    RetryAfterTooLongError,
    ThrottleError,
)
from .logger import get_logger
from .wbi import WbiSigner

logger = get_logger("http")

#: Retry-After 等待期间的分片睡眠上限（秒），保证暂停/取消可及时响应
_RETRY_WAIT_STEP = 0.5


class HTTPClient:
    """统一的 HTTP 客户端，集成反爬与重试策略。"""

    def __init__(self, settings, hooks=None):
        """使用全局 :class:`Settings` 初始化客户端。

        Args:
            settings: 配置对象（含 http / user_agent / cookie 段）。
            hooks: 可选 :class:`~bili_crawler.crawlers.base.CrawlHooks`；
                提供后，Retry-After 等待期间会响应暂停 / 取消信号。
        """
        self.settings = settings
        self.hooks = hooks
        # 可注入的时钟 / 休眠函数（测试用假时钟，生产为系统实现）
        self._utcnow = lambda: datetime.now(timezone.utc)
        self._monotonic = time.monotonic
        self._sleep = time.sleep
        http_cfg = settings.http
        ua_cfg = settings.user_agent
        cookie_cfg = settings.cookie

        self.timeout = float(http_cfg.get("timeout", 15))
        self.rate_limiter = RateLimiter(
            http_cfg.get("delay_min", 0.5), http_cfg.get("delay_max", 1.5)
        )
        self.ua_pool = UserAgentPool(
            ua_cfg.get("pool"), rotate=ua_cfg.get("rotate", True)
        )
        self.retry = RetryPolicy(
            http_cfg.get("max_retries", 3), http_cfg.get("backoff_base", 1.0)
        )
        self.wbi = WbiSigner(self)

        self.session = requests.Session()
        proxy = http_cfg.get("proxy")
        if proxy:
            self.session.proxies.update({"http": proxy, "https": proxy})
        cookie = (cookie_cfg.get("session") or "").strip()
        if cookie:
            self.session.headers["Cookie"] = cookie
        # 默认 Referer，规避部分接口的防盗链校验
        self.session.headers["Referer"] = "https://www.bilibili.com"

    # ----- 内部辅助 -----
    def _build_headers(self, extra: dict | None) -> dict:
        """构造请求头：注入随机 UA，合并调用方额外头。"""
        headers = {"User-Agent": self.ua_pool.random()}
        if extra:
            headers.update(extra)
        return headers

    # ----- Retry-After 等待 -----
    def _call_hooks(self, name: str) -> None:
        hooks = self.hooks
        if hooks is None:
            return
        fn = getattr(hooks, name, None)
        if callable(fn):
            fn()

    def _wait_until(self, deadline: float) -> None:
        """分片等待到 ``deadline``（monotonic 秒），期间响应暂停 / 取消。

        - 暂停：调用 ``hooks.on_pause()`` 阻塞至恢复，恢复后仍不得早于截止时间；
        - 取消：``hooks.should_stop()`` 为真时抛出 :class:`CancelledError`，
          由采集层捕获为 CANCELLED，**不会继续重试**。
        """
        while True:
            self._call_hooks("on_pause")
            if self.hooks is not None:
                should_stop = getattr(self.hooks, "should_stop", None)
                if callable(should_stop) and should_stop():
                    raise CancelledError("任务已被取消")
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                return
            self._sleep(min(_RETRY_WAIT_STEP, remaining))

    def _backoff_wait(self, attempt: int) -> None:
        """普通退避等待（网络异常 / 5xx）；有 hooks 时响应暂停与取消。"""
        backoff = self.retry.delay_for(attempt)
        if self.hooks is None:
            self._sleep(backoff)
        else:
            self._wait_until(self._monotonic() + backoff)

    def _retry_wait(self, attempt: int, resp=None) -> None:
        """412/429 后的等待：服务器 ``Retry-After`` 为下限，与退避取较大者。

        - 合法且未过期的 ``Retry-After``：至少等待该时长；
        - 非法 / 缺失 / 已过期：走既有指数退避；
        - 超过安全预算：抛 :class:`RetryAfterTooLongError`（明确停止，不提前重试）。
        """
        backoff = self.retry.delay_for(attempt)
        server_wait = None
        if resp is not None:
            try:
                header = resp.headers.get("Retry-After")
            except (AttributeError, TypeError):
                header = None
            server_wait = parse_retry_after(header, now=self._utcnow())
        if server_wait is None:
            # 既有退避路径；有 hooks 时同样响应暂停/取消
            self._backoff_wait(attempt)
            return
        if math.isinf(server_wait):
            raise RetryAfterTooLongError(
                f"服务器要求等待超过安全上限 {MAX_RETRY_AFTER_SECONDS:.0f} 秒，已停止重试"
            )
        wait = max(server_wait, backoff)
        if self.hooks is None:
            self._sleep(wait)
        else:
            self._wait_until(self._monotonic() + wait)

    # ----- 核心请求 -----
    def request(
        self,
        method: str,
        url: str,
        params: dict | None = None,
        data: Any = None,
        json_body: Any = None,
        headers: dict | None = None,
        sign_wbi: bool = False,
        raw: bool = False,
    ):
        """发起一次 HTTP 请求，内置重试 / 退避 / 限流处理。

        Args:
            method: GET / POST 等。
            url: 请求地址。
            params: 查询参数，若 ``sign_wbi`` 为 True 将被签名。
            data / json_body: 请求体（表单 / JSON）。
            headers: 额外请求头。
            sign_wbi: 是否对 params 进行 WBI 签名。
            raw: True 时返回原始 bytes，否则返回 ``requests.Response``。

        Returns:
            原始字节（raw=True）或 Response 对象。

        Raises:
            NetworkError: 网络层失败且重试耗尽。
            RateLimitError: 触发 412/429 且重试耗尽。
            APIError: 其他 4xx/5xx 或业务逻辑错误。
        """
        if sign_wbi and params is not None:
            params = self.wbi.sign(params)

        last_exc: Exception | None = None
        for attempt in range(self.retry.max_retries + 1):
            if attempt > 0 and self.hooks is not None:
                # 等待结束后、下一次请求前再次确认取消，避免取消后仍发起重试
                should_stop = getattr(self.hooks, "should_stop", None)
                if callable(should_stop) and should_stop():
                    raise CancelledError("任务已被取消")
            self.rate_limiter.wait()
            h = self._build_headers(headers)
            try:
                resp = self.session.request(
                    method,
                    url,
                    params=params,
                    data=data,
                    json=json_body,
                    headers=h,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_exc = NetworkError(f"网络请求失败: {exc}")
                logger.warning("网络异常（第%d次）: %s", attempt + 1, exc)
                if attempt < self.retry.max_retries:
                    self._backoff_wait(attempt)
                    self.rate_limiter.adapt(True)
                    continue
                raise last_exc

            # ---- 状态码处理 ----
            if resp.status_code in (412, 429):
                self.rate_limiter.adapt(True)
                logger.warning("触发风控/限流 HTTP %d（第%d次）", resp.status_code, attempt + 1)
                if attempt < self.retry.max_retries:
                    # 服务器 Retry-After 是下一次请求等待的下限；无剩余次数则直接结束
                    self._retry_wait(attempt, resp)
                    continue
                raise RateLimitError(f"触发风控/限流，重试耗尽 (HTTP {resp.status_code})")
            if resp.status_code >= 500:
                logger.warning("服务端错误 HTTP %d（第%d次）", resp.status_code, attempt + 1)
                if attempt < self.retry.max_retries:
                    self._backoff_wait(attempt)
                    continue
                raise APIError(f"服务端错误，重试耗尽 (HTTP {resp.status_code})")
            if resp.status_code >= 400:
                raise APIError(f"客户端错误 HTTP {resp.status_code}: {resp.text[:200]}")
            # 成功：平稳回落限速
            self.rate_limiter.adapt(False)
            return resp.content if raw else resp

        # 理论不可达，保险兜底
        raise APIError(f"请求重试后仍失败: {last_exc}")

    # ----- 便捷方法 -----
    def get_json(self, url: str, params: dict | None = None, sign_wbi: bool = False) -> dict:
        """GET 并解析 JSON，校验 B站业务 code。"""
        resp = self.request("GET", url, params=params, sign_wbi=sign_wbi)
        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise ParseError(f"响应不是合法 JSON: {exc}") from exc
        # B站统一接口约定：code != 0 表示业务错误
        if isinstance(payload, dict) and payload.get("code", 0) not in (0, None):
            code = payload.get("code")
            msg = payload.get("message", "")
            # 业务级风控码：账号短时间请求过多导致的临时冷却，非 Cookie 失效
            if code in (-403, -412, -509):
                raise ThrottleError(
                    f"账号被 B站临时限流（业务码 {code}：{msg}）。"
                    f"多为短时间请求过于频繁触发的风控冷却，建议暂停 10~30 分钟后再试，"
                    f"期间不要反复请求；如急需可降低并发与请求频率。"
                )
            raise APIError(
                f"接口返回业务错误 code={code} message={msg}"
            )
        return payload

    def get_bytes(self, url: str, params: dict | None = None, sign_wbi: bool = False) -> bytes:
        """GET 并返回原始字节（用于 protobuf / 二进制）。"""
        return self.request("GET", url, params=params, sign_wbi=sign_wbi, raw=True)

    def get_text(self, url: str, params: dict | None = None, sign_wbi: bool = False) -> str:
        """GET 并返回文本。"""
        resp = self.request("GET", url, params=params, sign_wbi=sign_wbi)
        return resp.text
