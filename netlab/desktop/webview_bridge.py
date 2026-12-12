"""pywebview 桥：能力与 Qt 版 `bridge.Bridge` 一致，但不依赖 PySide6。

约定：
- 方法名用 snake_case，pywebview 会以 Promise 形式暴露给 JS
  （前端通过 `static/desktop-shim.js` 映射回 camelCase + 回调风格）；
- 只把"用户在原生对话框里选中的路径"交给网页，网页不能自己指定任意路径读写；
- 工程内容一律经过 `netlab.project` 校验后原子写入。
"""

from __future__ import annotations

import base64
import json
import os
import re
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from ..core.model.path_guard import allow_user_path, ensure_allowed_path
from ..core.model.project import (
    PROJECT_SUFFIX,
    atomic_write,
    compute_checksum,
    load_project_raw,
    project_to_text,
    validate_project,
)
from ..core.model.workspace import load_settings
from .path_trust import is_trusted_path, remember_path

_FILE_TYPES = (
    "Netlab 工程 (*.netlab)",
    "所有文件 (*.*)",
)


def _library_root() -> Path:
    configured = str(load_settings().get("library_root") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.cwd() / "library"


def _validate_for_file(payload: Any) -> dict[str, Any]:
    """存盘用校验：模块引用解析不了也不挡存盘（降级后把 blocks 换回原始引用）。"""
    library = str(_library_root())
    try:
        return validate_project(payload, library=library)
    except Exception:
        pass
    project = validate_project(payload, library=library, allow_degraded=True)
    original_blocks = (
        (payload or {}).get("blocks") if isinstance(payload, dict) else None
    )
    if original_blocks is not None:
        project["blocks"] = json.loads(json.dumps(original_blocks))
    project.pop("degraded", None)
    project.pop("checksum", None)
    project["checksum"] = compute_checksum(project)
    return project


def _autosave_dir() -> Path:
    """与 Qt 版一致：%APPDATA%/Netlab/NetlabDesktop（QStandardPaths AppDataLocation）。"""
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "Netlab" / "NetlabDesktop"


_JS_API_WHITELIST = frozenset(
    {
        # 文件能力（对应 frontend/desktop-shim.js 暴露的 11 个方法）
        "save_project",
        "save_project_to",
        "save_text",
        "save_bytes",
        "open_project",
        "open_project_path",
        "current_path",
        "has_autosave",
        "recover_autosave",
        "autosave",
        "clear_autosave",
        # 窗口控制（6 个方法）
        "window_toggle_maximize",
        "window_rect",
        "window_move_to",
        "window_resize",
        "window_minimize",
        "window_close",
    }
)

# 单个字符串参数容量上限（工程 JSON、base64 导出数据）：64 MiB。
_MAX_JS_STRING = 64 * 1024 * 1024


def _js_str(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"参数 {name} 必须是字符串")
    if len(value) > _MAX_JS_STRING:
        raise ValueError(f"参数 {name} 超出允许长度")
    return value


def _js_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"参数 {name} 必须是数字")
    return int(value)


# 错误/日志脱敏：单条信息上限，以及与连接 token 相关的查询参数。
_MAX_ERROR_CHARS = 300
_TOKEN_QUERY_RE = re.compile(r"(?i)([?&]tkn=)[^&\s\"']+")


def _redact_text(text: str) -> str:
    """隐去连接 token，并截断超长内容（可能夹带工程数据），避免写入日志/页面。"""
    text = _TOKEN_QUERY_RE.sub(r"\1***", text)
    if len(text) > _MAX_ERROR_CHARS:
        text = text[:_MAX_ERROR_CHARS] + "…"
    return text


def _js_error(exc: BaseException) -> str:
    return "__error__" + _redact_text(str(exc))


class JsApi:
    """pywebview 的 js_api 白名单代理。

    pywebview 会把对象上所有公开方法（以及公开的非可调用属性递归展开）暴露给
    页面脚本；直接把 ``WebviewBridge`` 交出去会连带暴露 attach / command /
    set_dirty 等仅供应壳内部使用的方法，扩大攻击面。这里只暴露前端
    ``desktop-shim.js`` 真正调用到的方法，并在委托前校验入参类型与长度；
    command / attach / set_dirty 不再对网页可见。
    """

    __slots__ = ("_bridge",)

    def __init__(self, bridge: "WebviewBridge") -> None:
        self._bridge = bridge

    # ---- 文件能力 ---------------------------------------------------
    def save_project(self, payload_json: Any, suggested_name: Any = "") -> str:
        try:
            name = (
                ""
                if suggested_name is None
                else _js_str(suggested_name, "suggested_name")
            )
            return self._bridge.save_project(
                _js_str(payload_json, "payload_json"), name
            )
        except Exception as exc:
            return _js_error(exc)

    def save_project_to(self, path: Any, payload_json: Any) -> str:
        try:
            return self._bridge.save_project_to(
                _js_str(path, "path"), _js_str(payload_json, "payload_json")
            )
        except Exception as exc:
            return _js_error(exc)

    def save_text(self, default_name: Any, text: Any) -> str:
        try:
            return self._bridge.save_text(
                _js_str(default_name, "default_name"), _js_str(text, "text")
            )
        except Exception as exc:
            return _js_error(exc)

    def save_bytes(self, default_name: Any, data_base64: Any) -> str:
        try:
            return self._bridge.save_bytes(
                _js_str(default_name, "default_name"),
                _js_str(data_base64, "data_base64"),
            )
        except Exception as exc:
            return _js_error(exc)

    def open_project(self) -> str:
        return self._bridge.open_project()

    def open_project_path(self, path: Any) -> str:
        try:
            return self._bridge.open_project_path(_js_str(path, "path"))
        except Exception as exc:
            return _js_error(exc)

    def current_path(self) -> str:
        return self._bridge.current_path()

    def has_autosave(self) -> bool:
        return self._bridge.has_autosave()

    def recover_autosave(self) -> str:
        return self._bridge.recover_autosave()

    def autosave(self, payload_json: Any) -> str:
        try:
            return self._bridge.autosave(_js_str(payload_json, "payload_json"))
        except Exception:
            return ""

    def clear_autosave(self) -> bool:
        return self._bridge.clear_autosave()

    # ---- 窗口控制 ---------------------------------------------------
    def window_minimize(self) -> bool:
        return self._bridge.window_minimize()

    def window_toggle_maximize(self) -> bool:
        return self._bridge.window_toggle_maximize()

    def window_close(self) -> bool:
        return self._bridge.window_close()

    def window_rect(self) -> list[int]:
        return self._bridge.window_rect()

    def window_resize(self, x: Any, y: Any, width: Any, height: Any) -> bool:
        try:
            return self._bridge.window_resize(
                _js_int(x, "x"),
                _js_int(y, "y"),
                _js_int(width, "width"),
                _js_int(height, "height"),
            )
        except Exception:
            return False

    def window_move_to(self, x: Any, y: Any) -> bool:
        try:
            return self._bridge.window_move_to(_js_int(x, "x"), _js_int(y, "y"))
        except Exception:
            return False


class WebviewBridge:
    """暴露给网页的原生能力。"""

    def __init__(self, url: str = "") -> None:
        self.url = url
        self._window: Any = None
        self._dirty = False
        self._maxed = False
        self._current_path = ""
        self._last_directory = str(Path.home())

    def attach(self, window: Any) -> None:
        self._window = window

    def js_api(self) -> "JsApi":
        """返回只暴露白名单方法的 js_api 代理，供 pywebview 使用。"""
        return JsApi(self)

    # ---- 内部 -----------------------------------------------------------
    def _autosave_path(self) -> Path:
        return _autosave_dir() / "autosave.netlab"

    def _dialog(
        self,
        *,
        save: bool,
        default_name: str = "",
        file_types: tuple[str, ...] | None = None,
    ) -> str:
        import webview

        if self._window is None:
            return ""
        try:
            if save:
                result = self._window.create_file_dialog(
                    webview.SAVE_DIALOG,
                    directory=self._last_directory,
                    save_filename=default_name,
                    file_types=file_types or _FILE_TYPES,
                )
            else:
                result = self._window.create_file_dialog(
                    webview.OPEN_DIALOG,
                    directory=self._last_directory,
                    allow_multiple=False,
                    file_types=_FILE_TYPES,
                )
        except Exception:
            return ""
        if not result:
            return ""
        if isinstance(result, (list, tuple)):
            return str(result[0]) if result else ""
        return str(result)

    # ---- 供网页调用 -----------------------------------------------------
    def save_project(self, payload_json: str, suggested_name: str = "") -> str:
        try:
            payload = _validate_for_file(json.loads(payload_json))
            default_name = (
                suggested_name or payload.get("name") or "netlab-project"
            ).strip()
            if not default_name.lower().endswith(PROJECT_SUFFIX):
                default_name += PROJECT_SUFFIX
            path = self._dialog(save=True, default_name=default_name)
            if not path:
                return ""
            if not path.lower().endswith(PROJECT_SUFFIX):
                path += PROJECT_SUFFIX
            with allow_user_path(path):
                atomic_write(path, payload)
            remember_path(path)
            self._current_path = path
            self._last_directory = str(Path(path).parent)
            self._dirty = False
            return path
        except Exception as exc:
            return _js_error(exc)

    def save_project_to(self, path: str, payload_json: str) -> str:
        try:
            target = str(path or "").strip()
            if not target:
                return ""
            if not target.lower().endswith(PROJECT_SUFFIX):
                target += PROJECT_SUFFIX
            payload = _validate_for_file(json.loads(payload_json))
            context = (
                allow_user_path(target) if is_trusted_path(target) else nullcontext()
            )
            with context:
                atomic_write(target, payload)
            self._current_path = target
            self._last_directory = str(Path(target).parent)
            self._dirty = False
            return target
        except Exception as exc:
            return _js_error(exc)

    def save_bytes(self, default_name: str, data_base64: str) -> str:
        """把二进制导出（PNG/PDF/ZIP 等）写到用户在原生对话框里选的路径。

        网页只传 base64 数据，不接触文件路径；每次导出都显式弹保存对话框。
        返回真实写入路径；用户取消返回 ""；失败返回 "__error__<原因>"。
        """
        try:
            name = (default_name or "export.bin").strip() or "export.bin"
            payload = base64.b64decode(str(data_base64 or ""), validate=True)
            suffix = Path(name).suffix or ".bin"
            file_types = (
                f"{suffix.lstrip('.').upper()} 文件 (*{suffix})",
                "所有文件 (*.*)",
            )
            path = self._dialog(save=True, default_name=name, file_types=file_types)
            if not path:
                return ""
            target = str(path)
            if suffix and not target.lower().endswith(suffix.lower()):
                target += suffix
            with allow_user_path(target):
                atomic_write(target, payload)
            remember_path(target)
            self._last_directory = str(Path(target).parent)
            return target
        except Exception as exc:
            return _js_error(exc)

    def save_text(self, default_name: str, text: str) -> str:
        """把导出文本（SVG/JSON 等）写到用户在原生对话框里选的路径。

        每次调用都弹保存对话框（导出必须显式选文件夹，不做静默落盘），
        对话框默认停在上次用过的目录。文本按 UTF-8 + LF 写入，
        避免 Windows 默认换行污染 SVG/JSON 的内容与哈希。
        返回真实写入路径；用户取消返回 ""；失败返回 "__error__<原因>"。
        """
        try:
            name = (default_name or "export.txt").strip() or "export.txt"
            suffix = Path(name).suffix or ".txt"
            file_types = (
                f"{suffix.lstrip('.').upper()} 文件 (*{suffix})",
                "所有文件 (*.*)",
            )
            path = self._dialog(save=True, default_name=name, file_types=file_types)
            if not path:
                return ""
            target = Path(path)
            if not target.suffix:
                target = target.with_suffix(suffix)
            with allow_user_path(target):
                target.write_text(str(text), encoding="utf-8", newline="\n")
            remember_path(target)
            self._last_directory = str(target.parent)
            return str(target)
        except Exception as exc:
            return _js_error(exc)

    def open_project(self) -> str:
        try:
            path = self._dialog(save=False)
            if not path:
                return ""
            with allow_user_path(path):
                text = self.open_project_path(path)
            if text:
                remember_path(path)
            return text
        except Exception as exc:
            return _js_error(exc)

    def open_project_path(self, path: str) -> str:
        try:
            target = Path(str(path or "")).expanduser()
            context = (
                allow_user_path(target) if is_trusted_path(target) else nullcontext()
            )
            with context:
                ensure_allowed_path(target, purpose="打开路径")
                if not target.is_file():
                    return ""
                project = load_project_raw(target)
            self._current_path = str(target)
            self._last_directory = str(target.parent)
            self._dirty = False
            return project_to_text(project)
        except Exception as exc:
            return _js_error(exc)

    def current_path(self) -> str:
        return self._current_path

    def autosave(self, payload_json: str) -> str:
        try:
            payload = _validate_for_file(json.loads(payload_json))
            path = self._autosave_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(path, payload)
            return str(path)
        except Exception:
            return ""

    def has_autosave(self) -> bool:
        try:
            return self._autosave_path().is_file()
        except Exception:
            return False

    def recover_autosave(self) -> str:
        try:
            path = self._autosave_path()
            if not path.is_file():
                return ""
            return project_to_text(load_project_raw(path))
        except Exception as exc:
            return _js_error(exc)

    def clear_autosave(self) -> bool:
        try:
            self._autosave_path().unlink(missing_ok=True)
            return True
        except Exception:
            return False

    @property
    def dirty(self) -> bool:
        return self._dirty

    def set_dirty(self, flag: Any) -> bool:
        self._dirty = bool(flag)
        return self._dirty

    # ---- 窗口控制（无边框窗口的自绘按钮）---------------------------------
    def window_minimize(self) -> bool:
        try:
            self._window.minimize()
            return True
        except Exception:
            return False

    def window_toggle_maximize(self) -> bool:
        """返回切换后的最大化状态。"""
        try:
            if self._maxed:
                self._window.restore()
                self._maxed = False
            else:
                self._window.maximize()
                self._maxed = True
            return self._maxed
        except Exception:
            return False

    def window_close(self) -> bool:
        try:
            self._window.destroy()
            return True
        except Exception:
            return False

    def window_rect(self) -> list[int]:
        """当前窗口位置与尺寸，供页面自绘拖动计算。"""
        try:
            w = self._window
            return [int(w.x), int(w.y), int(w.width), int(w.height)]
        except Exception:
            return [0, 0, 0, 0]

    def window_resize(self, x: Any, y: Any, width: Any, height: Any) -> bool:
        """同时设置窗口位置与尺寸（无边框窗口的四边/四角缩放用）。"""
        try:
            self._window.resize(int(width), int(height))
            self._window.move(int(x), int(y))
            return True
        except Exception:
            return False

    def window_move_to(self, x: Any, y: Any) -> bool:
        """把窗口左上角移到 (x, y)。页面自绘拖动时按指针位移调用。"""
        try:
            self._window.move(int(x), int(y))
            return True
        except Exception:
            return False

    # ---- 供壳调用 -------------------------------------------------------
    def command(self, name: str, payload: Any = None) -> None:
        """把菜单/快捷键命令转给页面（页面侧 `window.netlabDesktopCommand`）。"""
        if self._window is None:
            return
        code = (
            "window.netlabDesktopCommand && window.netlabDesktopCommand("
            f"{json.dumps(str(name))}, {json.dumps(payload)})"
        )
        try:
            self._window.evaluate_js(code)
        except Exception:
            pass
