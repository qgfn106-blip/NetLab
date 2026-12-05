"""功能块库文件原子写入：临时文件 → fsync → 旧文件 .bak → os.replace。"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from ..common.limits import LimitError
from .path_guard import ensure_allowed_path

MAX_BLOCK_BYTES = 4_000_000


def atomic_write_text(path: str | os.PathLike[str], payload: str | bytes) -> Path:
    target = ensure_allowed_path(path, purpose="写入路径").expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = payload.encode("utf-8") if isinstance(payload, str) else bytes(payload)
    if len(data) > MAX_BLOCK_BYTES:
        raise LimitError("模块文件过大")
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if target.exists():
            backup = target.with_suffix(target.suffix + ".bak")
            shutil.copy2(target, backup)
        os.replace(temp_path, target)
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise
    return target


__all__ = ["atomic_write_text", "MAX_BLOCK_BYTES"]
