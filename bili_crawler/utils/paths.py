"""路径安全工具：任务 ID 校验与可信根目录边界判断。

设计要点：
- 任务 ID 采用严格白名单（``[A-Za-z0-9_-]{1,64}``），兼容现有
  ``uuid4().hex[:12]`` 生成的 ID，同时拒绝分隔符、点段、控制字符等。
- 用于拼接文件名的每个片段都单独校验，绝不把用户输入直接交给
  ``os.path.join``。
- 边界判断使用 ``os.path.commonpath`` 的组件边界语义，而不是字符串
  ``startswith``；不同盘符导致的 ``ValueError`` 一律视为越界。
- 通过 ``os.path.realpath`` 解析符号链接别名，链接指向根目录之外同样拒绝。
"""

from __future__ import annotations

import os
import re

# 兼容历史任务 ID（12 位十六进制），并允许常见的字母/数字/下划线/连字符
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# NUL 与其它控制字符：即便到达文件系统层也应提前拒绝
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class PathValidationError(ValueError):
    """路径片段非法，或规范化后越出可信根目录。"""


def is_valid_task_id(task_id: object) -> bool:
    """判断是否为合法任务 ID（严格白名单）。"""
    return isinstance(task_id, str) and bool(_TASK_ID_RE.fullmatch(task_id))


def validate_task_id(task_id: object) -> str:
    """校验任务 ID，非法时抛出 :class:`PathValidationError`。"""
    if not is_valid_task_id(task_id):
        raise PathValidationError("任务 ID 非法")
    return task_id  # type: ignore[return-value]


def _has_forbidden_chars(value: str) -> bool:
    return bool(_CONTROL_RE.search(value))


def _normalize_root(root: str) -> str:
    """规范化可信根目录（绝对路径 + 解析符号链接）。"""
    if not isinstance(root, str) or not root or _has_forbidden_chars(root):
        raise PathValidationError("导出根目录配置无效")
    return os.path.realpath(os.path.abspath(root))


def ensure_within_root(root: str, path: str) -> str:
    """校验 ``path`` 规范化后仍位于 ``root`` 内，返回规范化绝对路径。

    Args:
        root: 可信根目录（不存在也可，按路径语义判断）。
        path: 待校验路径（可为绝对路径，例如历史任务记录的 ``result_path``）。

    Raises:
        PathValidationError: 路径为空、含控制字符、跨盘符或越出根目录。
    """
    if not isinstance(path, str) or not path or _has_forbidden_chars(path):
        raise PathValidationError("导出路径非法")
    root_abs = _normalize_root(root)
    candidate = os.path.realpath(os.path.abspath(path))
    try:
        common = os.path.commonpath([root_abs, candidate])
    except ValueError:
        # Windows 下不同盘符没有公共路径，直接视为越界
        raise PathValidationError("导出路径越界") from None
    if os.path.normcase(common) != os.path.normcase(root_abs):
        raise PathValidationError("导出路径越界")
    return candidate


def join_within_root(root: str, *parts: str) -> str:
    """把若干个「单层文件名片段」安全地拼到可信根目录下。

    每个片段都必须是非空、不含分隔符/盘符/控制字符的普通名字，
    且不能是 ``.`` / ``..``。拼接结果再经 :func:`ensure_within_root` 复核。
    """
    root_abs = _normalize_root(root)
    for part in parts:
        if not isinstance(part, str) or not part:
            raise PathValidationError("导出路径片段非法")
        if _has_forbidden_chars(part) or part in (".", ".."):
            raise PathValidationError("导出路径片段非法")
        # 同时拒绝 POSIX 与 Windows 分隔符，避免跨平台行为差异
        if "/" in part or "\\" in part:
            raise PathValidationError("导出路径片段非法")
        if os.path.isabs(part) or os.path.splitdrive(part)[0]:
            raise PathValidationError("导出路径片段非法")
    candidate = os.path.join(root_abs, *parts)
    return ensure_within_root(root_abs, candidate)
