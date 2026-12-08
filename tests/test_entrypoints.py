"""测试入口回归：旧冒烟脚本仍可直接运行，pytest 至少收集到用例。

这些用例本身会以子进程方式执行 ``tests/smoke.py`` 与
``tests/douyin_smoke.py``，确保它们的原命令与断言不被破坏。
"""

from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")


def _run(script: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
    )


def test_smoke_script_runs():
    proc = _run(os.path.join(TESTS, "smoke.py"))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "全部冒烟测试通过" in proc.stdout


def test_douyin_smoke_script_runs():
    proc = _run(os.path.join(TESTS, "douyin_smoke.py"))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "全部抖音离线测试通过" in proc.stdout


def test_pytest_collects_tests():
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", TESTS, "--collect-only", "-q"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "no tests ran" not in proc.stdout
    assert "collected 0 items" not in proc.stdout
