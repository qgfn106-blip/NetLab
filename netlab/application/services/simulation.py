"""仿真用例：只协调 Runtime 生命周期，不实现任何数值算法。"""
from __future__ import annotations

from pathlib import Path
from typing import Any


class SimulationService:
    def __init__(self) -> None:
        self._runtimes: dict[str, Any] = {}
        self._counter = 0

    def create(self, compiled: Any, *, runtime_id: str | None = None) -> str:
        from ...core.runtime.runtime import Runtime

        identifier = runtime_id or "runtime-" + str(self._counter + 1)
        self._counter += 1
        runtime = Runtime(compiled)
        runtime.initialize()
        self._runtimes[identifier] = runtime
        return identifier

    def runtime(self, identifier: str) -> Any:
        try:
            return self._runtimes[identifier]
        except KeyError as exc:
            raise KeyError("未知 Runtime: " + identifier) from exc

    def step(self, identifier: str, dt: float | None = None) -> dict[str, Any]:
        return self.runtime(identifier).step(dt)

    def pause(self, identifier: str) -> None:
        self.runtime(identifier).pause()

    def resume(self, identifier: str) -> None:
        self.runtime(identifier).resume()

    def reset(self, identifier: str) -> None:
        self.runtime(identifier).reset()

    def save_snapshot(self, identifier: str, path: str | Path) -> Path:
        return self.runtime(identifier).save_snapshot(str(path))

    def restore_snapshot(self, identifier: str, path: str | Path) -> None:
        self.runtime(identifier).restore_from_file(str(path))

    def dispose(self, identifier: str) -> None:
        runtime = self._runtimes.pop(identifier)
        runtime.dispose()
