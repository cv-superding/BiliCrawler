#!/usr/bin/env python3
"""Seed clearly-synthetic demo tasks for the offline README screenshots.

Writes only into docs/demo/data/{state,results}. It does not touch the
repository's data/ directory, config.yaml, or any source file. Every value is
fabricated (示例用户 / 合成演示) and no real account data is read.

Run with: python -B docs/demo/seed_demo_data.py
"""

from __future__ import annotations

import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SB = os.path.join(ROOT, "docs", "demo", "data")
STATE_DIR = os.path.join(SB, "state")
RAW_DIR = os.path.join(SB, "results")
EXPORT_DIR = os.path.join(SB, "exports")

for d in (STATE_DIR, RAW_DIR, EXPORT_DIR):
    os.makedirs(d, exist_ok=True)


def iso(ts: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts))


def danmaku_records(bvid: str, count: int) -> list:
    texts = [
        "这条是合成演示弹幕", "界面演示数据，请勿当真", "温柔的画面配色真舒服",
        "莫奈色调很好看", "导出 CSV 中文不乱码", "断点续爬测试通过",
        "演示用弹幕 A", "演示用弹幕 B", "分P 采集示例",
    ]
    modes = [1, 1, 1, 4, 5, 1, 1, 1, 1]
    out = []
    base = 1_700_000_000
    for i in range(count):
        mode = modes[i % len(modes)]
        out.append({
            "id": 900000 + i,
            "id_str": str(900000 + i),
            "content": f"{texts[i % len(texts)]} #{i + 1}",
            "send_time": base + i * 37,
            "send_time_iso": iso(base + i * 37),
            "uid_hash": f"demo{i:03d}hash",
            "mode": mode,
            "mode_name": {1: "滚动", 4: "底部", 5: "顶部"}.get(mode, "未知"),
            "color": [16777215, 16646914, 16738740, 16777215][i % 4],
            "color_hex": ["#FFFFFF", "#FE0302", "#FF7204", "#FFFFFF"][i % 4],
            "fontsize": 25,
            "progress_ms": (i % 300) * 1000,
            "progress_sec": float(i % 300),
            "pool": 0,
            "weight": 10,
            "action": "",
            "bvid": bvid,
            "cid": 123456789,
            "page": 1,
        })
    return out


def comment_records(bvid: str, title: str, count: int) -> list:
    users = ["示例用户·青禾", "示例用户·白露", "示例用户·山岚", "示例用户·星野", "示例用户·南栀"]
    bodies = [
        "合成演示评论：整理好的数据可以直接导出。",
        "回复示例：任务队列里能看到进度条和日志。",
        "演示数据，仅用于界面截图。",
        "弹幕和评论都按统一 snake_case 字段导出。",
        "二级回复会保留 parent / root，能还原回复树。",
    ]
    out = []
    base = 1_700_100_000
    for i in range(count):
        root_id = 5000 + (i // 3)
        parent = 0 if i % 3 == 0 else root_id
        out.append({
            "评论类型": "根评论" if parent == 0 else "二级回复",
            "回复目标": "" if parent == 0 else users[0],
            "视频标题": title,
            "用户名": users[i % len(users)],
            "用户ID": 100000 + i,
            "用户等级": 4,
            "评论内容": bodies[i % len(bodies)],
            "点赞数": (i * 7) % 41,
            "回复数": 2 if parent == 0 else 0,
            "发布时间": iso(base + i * 600),
            "IP属地": "示例属地",
            "视频ID": bvid,
            "评论ID": root_id if parent == 0 else 6000 + i,
            "父评论ID": parent,
            "根评论ID": root_id,
        })
    return out


DEMO_VIDEO_TITLE = "示例视频 · 莫奈色调的黄昏河岸（合成演示）"
DEMO_AUTHOR = "示例UP主·河畔工坊"

tasks = []

# 1) completed danmaku task
tid1 = "demo1a2b3c4d5"
raw1 = {"kind": "danmaku", "records": danmaku_records("BV1xx411c7mD", 42),
        "meta": {"title": DEMO_VIDEO_TITLE, "author": DEMO_AUTHOR, "platform": "bilibili"}}
p1 = os.path.join(RAW_DIR, f"{tid1}.json")
with open(p1, "w", encoding="utf-8") as fh:
    json.dump(raw1, fh, ensure_ascii=False)
tasks.append({
    "task_id": tid1,
    "name": "B站弹幕采集 · BV1xx411c7mD",
    "kind": "danmaku",
    "platform": "bilibili",
    "params": {"input": "BV1xx411c7mD"},
    "status": "completed",
    "progress_current": 1,
    "progress_total": 1,
    "created_at": "2026-12-04 10:02:11",
    "finished_at": "2026-12-04 10:02:19",
    "result_path": p1,
    "error": "",
    "logs": [
        "视频《示例视频 · 莫奈色调的黄昏河岸（合成演示）》共 1 个分P，开始采集弹幕",
        "分P1 弹幕 42 条（累计 42）",
        "弹幕采集完成，共 42 条",
    ],
    "meta": {"title": DEMO_VIDEO_TITLE, "author": DEMO_AUTHOR, "platform": "bilibili"},
})

# 2) completed batch task (danmaku + comment)
tid2 = "demo6e7f8a9b0"
raw2 = {
    "kind": "batch",
    "danmaku": danmaku_records("BV1ab411c7mE", 12),
    "comment": comment_records("BV1ab411c7mE", "示例合集 · 河畔手记（合成演示）", 9),
    "meta": {"title": "批量采集（collection）· 共 3 个视频", "author": "", "platform": "bilibili"},
}
p2 = os.path.join(RAW_DIR, f"{tid2}.json")
with open(p2, "w", encoding="utf-8") as fh:
    json.dump(raw2, fh, ensure_ascii=False)
tasks.append({
    "task_id": tid2,
    "name": "B站批量采集 · https://space.bilibili.com/0000000",
    "kind": "batch",
    "platform": "bilibili",
    "params": {"source": "https://space.bilibili.com/0000000", "source_type": "auto",
               "kinds": ["danmaku", "comment"], "concurrency": 2},
    "status": "completed",
    "progress_current": 3,
    "progress_total": 3,
    "created_at": "2026-12-04 09:41:03",
    "finished_at": "2026-12-04 09:44:37",
    "result_path": p2,
    "error": "",
    "logs": [
        "来源解析出 3 个视频，已完成 0，待采集 3",
        "视频 1/3 采集完成",
        "视频 2/3 采集完成",
        "视频 3/3 采集完成",
        "批量采集完成，弹幕 12 条 / 评论 9 条",
    ],
    "meta": {"title": "批量采集（collection）· 共 3 个视频", "author": "", "platform": "bilibili"},
})

# 3) failed comment task (shows failure badge + error line)
tid3 = "demo2c3d4e5f6"
tasks.append({
    "task_id": tid3,
    "name": "B站评论采集 · BV1cd411c7mF",
    "kind": "comment",
    "platform": "bilibili",
    "params": {"input": "BV1cd411c7mF"},
    "status": "failed",
    "progress_current": 0,
    "progress_total": 0,
    "created_at": "2026-12-04 09:20:44",
    "finished_at": "2026-12-04 09:20:52",
    "result_path": "",
    "error": "合成演示：示例错误（离线演示环境不发起平台请求）",
    "logs": ["视频《示例视频（合成演示）》开始采集评论（排序=time）"],
    "meta": {},
})

# 4) cancelled task
tid4 = "demo7a8b9c0d1"
tasks.append({
    "task_id": tid4,
    "name": "抖音评论采集 · 7340000000000000000",
    "kind": "comment",
    "platform": "douyin",
    "params": {"input": "7340000000000000000"},
    "status": "cancelled",
    "progress_current": 0,
    "progress_total": 0,
    "created_at": "2026-12-04 09:12:05",
    "finished_at": "2026-12-04 09:12:31",
    "result_path": "",
    "error": "",
    "logs": ["已取消（合成演示任务）"],
    "meta": {},
})

with open(os.path.join(STATE_DIR, "tasks.json"), "w", encoding="utf-8") as fh:
    json.dump(tasks, fh, ensure_ascii=False, indent=2)

print("seeded", len(tasks), "synthetic tasks ->", STATE_DIR)
print("raw files ->", RAW_DIR)
