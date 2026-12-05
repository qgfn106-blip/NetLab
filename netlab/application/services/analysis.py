"""分析用例服务：Application 层统一转发核心计算分析能力。"""
from __future__ import annotations

from typing import Any


class AnalysisService:
    """把分析操作收敛为应用用例，避免接口层直接拼接核心计算调用。"""

    def run(self, operation: str, **kwargs: Any) -> Any:
        from ...core.compute import analysis

        function = getattr(analysis, operation, None)
        if not callable(function):
            raise ValueError(f"未知分析操作: {operation}")
        return analysis.run_with_timeout(lambda: function(**kwargs), label=operation)
