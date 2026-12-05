"""原子文件写入：先写同目录临时文件，再 ``os.replace`` 覆盖目标。

语义边界（务必如实理解，不要过度承诺）：
- **读者**：``os.replace`` 是同一文件系统内的原子重命名，读者要么看到完整
  旧文件，要么看到完整新文件，不会读到半截内容。
- **并发写**：不提供锁或事务。多个线程/进程同时写入同一目标时按
  「最后完成 replace 的写入者获胜」（last-writer-wins），各自使用独立临时
  文件名，不会互相截断或共享临时文件。
- **持久性**：不声称掉电/崩溃后数据必然保留；仅尽力 ``fsync`` 文件内容。
- **Windows**：若目标正被其它进程以不共享删除的方式打开，``os.replace``
  可能抛出 ``PermissionError``；本函数会短暂重试等待句柄释放，仍失败则
  旧目标保持不变，只清理自己创建的临时文件后把异常抛给调用方。
- **权限**：临时文件由 :func:`tempfile.mkstemp` 以最小权限创建（POSIX 下
  为 0600）；若目标已存在则尝试沿用其权限位，避免意外放宽。Windows 上
  新文件继承目录 ACL，替换后通常与目录默认一致。
"""

from __future__ import annotations

import os
import stat
import tempfile
import time
from typing import Optional

#: Windows 下读者持有目标文件句柄时 ``os.replace`` 会抛 ``PermissionError``
#: （Python 的 open 不含 FILE_SHARE_DELETE）。短暂重试等待读者释放即可，
#: 不做长时间忙等；超过预算仍失败则如实抛错并保留旧目标。
_REPLACE_ATTEMPTS = 50
_REPLACE_RETRY_DELAY = 0.02


def _replace_with_retry(src: str, dst: str) -> None:
    """``os.replace`` 的短重试封装。

    仅在 Windows 上对文件锁导致的 ``PermissionError`` 重试；POSIX 下的权限
    错误是真实错误，立即抛出，不做无谓等待。
    """
    if os.name != "nt":
        os.replace(src, dst)
        return
    last_exc: Optional[OSError] = None
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_exc = exc
            if attempt == _REPLACE_ATTEMPTS - 1:
                break
            time.sleep(_REPLACE_RETRY_DELAY)
    assert last_exc is not None
    raise last_exc


def _preserve_mode(tmp_path: str, target_path: str) -> None:
    """尽量沿用已存在目标的权限位；失败则忽略（不改变安全默认值）。"""
    try:
        mode = stat.S_IMODE(os.stat(target_path).st_mode)
    except OSError:
        return
    try:
        os.chmod(tmp_path, mode)
    except OSError:
        pass


def atomic_write_text(
    path: str,
    text: str,
    encoding: str = "utf-8",
    newline: Optional[str] = None,
) -> None:
    """原子地把 ``text`` 写入 ``path``。

    Args:
        path: 目标文件路径；其所在目录必须已存在（调用方负责创建）。
        text: 待写入的完整文本内容。
        encoding: 文本编码（如 ``utf-8`` / ``utf-8-sig``）。
        newline: 传给 ``open`` 的换行策略，默认 ``None``（不转换）。

    Raises:
        OSError: 创建临时文件、写入、关闭或替换任一步失败；旧目标保持不变，
            本轮创建的临时文件会被清理。
    """
    target = os.path.abspath(path)
    directory = os.path.dirname(target) or "."
    prefix = f".{os.path.basename(target)}."
    fd = -1
    tmp_path: Optional[str] = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=directory)
        _preserve_mode(tmp_path, target)
        with os.fdopen(fd, "w", encoding=encoding, newline=newline) as fh:
            fd = -1  # 已移交文件对象管理
            fh.write(text)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                # 某些文件系统不支持 fsync；不影响原子替换语义
                pass
        _replace_with_retry(tmp_path, target)
        tmp_path = None  # 已成功替换，不再清理
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_path is not None:
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def atomic_write_bytes(path: str, data: bytes) -> None:
    """原子地把 ``data`` 写入 ``path``（二进制）。

    语义与 :func:`atomic_write_text` 相同。
    """
    target = os.path.abspath(path)
    directory = os.path.dirname(target) or "."
    prefix = f".{os.path.basename(target)}."
    fd = -1
    tmp_path: Optional[str] = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=directory)
        _preserve_mode(tmp_path, target)
        with os.fdopen(fd, "wb") as fh:
            fd = -1
            fh.write(data)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        _replace_with_retry(tmp_path, target)
        tmp_path = None
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_path is not None:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
