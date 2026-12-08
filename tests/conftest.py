"""pytest 共享夹具：把项目根目录加入 ``sys.path``，并禁止任何真实网络请求。

这些测试全部离线运行。为防止误触真实平台，本文件在所有测试开始前把
``socket.socket.connect`` 替换为直接抛错的实现——任何意外的出站连接都会
立即失败，而不是悄悄访问 B站 / 抖音。
"""

from __future__ import annotations

import os
import socket
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class NetworkBlockedError(RuntimeError):
    """测试期间出现出站网络连接。"""


@pytest.fixture(autouse=True)
def _block_outbound_network(monkeypatch):
    """自动应用：任何 socket 连接立即失败（含 DNS 前的 connect）。"""

    def _blocked_connect(self, address, *args, **kwargs):  # noqa: ANN001
        raise NetworkBlockedError(f"测试禁止网络连接: {address!r}")

    monkeypatch.setattr(socket.socket, "connect", _blocked_connect, raising=True)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked_connect, raising=True)
    yield
