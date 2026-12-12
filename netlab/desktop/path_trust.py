"""桌面桥的用户信任路径（R05）。

只记录用户在原生文件对话框里亲自选中的路径，用于跨重启继续打开/保存
同一工程；网页自报的任意路径仍需通过 :mod:`netlab.core.model.path_guard`
的允许根校验。
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

_LOCK = threading.Lock()
_MAX_PATHS = 200


def _trust_file() -> Path:
    return Path.home() / ".netlab" / "trusted_paths.json"


def _normalize(path: str | os.PathLike[str]) -> str:
    return os.path.normcase(str(Path(path).expanduser().resolve(strict=False)))


def _load() -> list[str]:
    try:
        data = json.loads(_trust_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, str) and item.strip()]


def _save(paths: list[str]) -> None:
    target = _trust_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    temp.write_text(
        json.dumps(paths[-_MAX_PATHS:], ensure_ascii=False), encoding="utf-8"
    )
    os.replace(temp, target)


def remember_path(path: str | os.PathLike[str]) -> None:
    if not str(path).strip():
        return
    try:
        normalized = _normalize(path)
    except OSError:
        return
    with _LOCK:
        paths = [item for item in _load() if item != normalized]
        paths.append(normalized)
        try:
            _save(paths)
        except OSError:
            pass


def is_trusted_path(path: str | os.PathLike[str]) -> bool:
    if not str(path).strip():
        return False
    try:
        normalized = _normalize(path)
    except OSError:
        return False
    with _LOCK:
        return normalized in _load()
