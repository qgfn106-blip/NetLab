"""结果导出用例服务：只负责应用层导出编排，不承载数值计算。"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Mapping

from ...infrastructure.filesystem import atomic_write_text


class ResultExportService:
    """导出结构化结果；目标目录由调用方给定，不隐式选择工程路径。"""

    def export(
        self,
        payload: Mapping[str, Any] | list[Any],
        *,
        directory: str | Path,
        name: str = "results",
        format: str = "json",
    ) -> dict[str, Any]:
        suffix = format.lower()
        if suffix not in {"json", "csv"}:
            raise ValueError(f"不支持的导出格式: {format}")
        target = Path(directory) / f"{name}.{suffix}"
        if suffix == "json":
            atomic_write_text(target, json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            rows = payload if isinstance(payload, list) else [payload]
            buffer = io.StringIO()
            fieldnames = sorted({key for row in rows if isinstance(row, Mapping) for key in row}) or ["value"]
            writer = csv.DictWriter(buffer, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(row if isinstance(row, Mapping) else {"value": row} for row in rows)
            atomic_write_text(target, buffer.getvalue())
        return {"path": str(target), "bytes": target.stat().st_size, "format": suffix}
