"""JSON 导出器：使用 UTF-8 BOM，确保 Windows / Excel 下中文不乱码。"""

from __future__ import annotations

import json
from typing import List

from ..utils.atomic_io import atomic_write_text
from .base import BaseExporter


class JsonExporter(BaseExporter):
    """将记录导出为带 BOM 的 UTF-8 JSON 文件。"""

    ext = "json"

    def export(self, records: List[dict], path: str, kind: str = "comment") -> str:
        """写入 JSON（数组）。文件头写入 UTF-8 BOM，Excel 可正确识别编码。

        Args:
            records: 字典列表。
            path: 目标路径（自动补 .json）。
            kind: 采集类型（danmaku / comment）；JSON 不区分表头，仅作接口对齐。

        Returns:
            str: 实际文件路径。
        """
        path = self._with_ext(path, self.ext)
        self._ensure_dir(path)
        # \u5148\u5728\u5185\u5b58\u4e2d\u5b8c\u6210\u5e8f\u5217\u5316\uff0c\u518d\u539f\u5b50\u66ff\u6362\uff1b\u5e8f\u5217\u5316\u5931\u8d25\u4e0d\u4f1a\u7834\u574f\u65e2\u6709\u6587\u4ef6
        payload = "\ufeff" + json.dumps(records, ensure_ascii=False, indent=2)
        atomic_write_text(path, payload, encoding="utf-8")
        return path
