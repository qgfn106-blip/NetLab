"""插件安全边界：信任策略、平台能力矩阵与运行时审计守卫。

安全模型（与 docs/architecture 的插件治理一致）：

* **first-party**：随 NetLab 安装包/源码树分发的插件，可在进程内加载；
* **trusted**：第三方插件，必须由用户在插件中心显式授权（记录 id/version/
  权限摘要），之后才可在进程内加载；
* **unverified**：默认拒绝（旧版宿主可用 allow_unverified=True 的兼容策略）；
* **isolated**：要求 OS 级文件/网络/进程隔离。当前平台矩阵若没有可靠实现，
  加载直接拒绝，绝不降级为宿主用户全权限执行。

进程内加载的插件始终受 :class:`PluginSecurityContext` 的审计钩子约束：
插件代码发起的 open/socket/subprocess/ctypes 等操作会被拦截，按 manifest
权限授予决定放行范围。这是 Python 运行时强制，不是 manifest 静态检查；它
与资源沙箱互补，但不宣称等价于 OS 级强制访问控制（矩阵见
:func:`security_capabilities`）。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any


class PluginSecurityError(RuntimeError):
    """插件安全策略拒绝加载或运行时越权。"""


@dataclass(frozen=True)
class PlatformSecurityCapabilities:
    """一个平台实际可用的插件隔离能力；False 表示未实现/不可用。"""

    platform: str
    filesystem_isolation: bool
    network_isolation: bool
    process_isolation: bool
    resource_limits: bool
    mechanism: str
    notes: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "filesystem_isolation": self.filesystem_isolation,
            "network_isolation": self.network_isolation,
            "process_isolation": self.process_isolation,
            "resource_limits": self.resource_limits,
            "mechanism": self.mechanism,
            "notes": self.notes,
        }


_CAPABILITY_MATRIX: MappingProxyType[str, PlatformSecurityCapabilities] = MappingProxyType({
    "windows": PlatformSecurityCapabilities(
        platform="windows",
        filesystem_isolation=False,
        network_isolation=False,
        process_isolation=True,
        resource_limits=True,
        mechanism="Job Object（资源/进程组）",
        notes=(
            "run_python_sandboxed 使用 Windows Job Object 限制内存/CPU/进程数并杀灭进程组；"
            "未实现 AppContainer/受限令牌的文件系统与网络隔离。"
        ),
    ),
    "linux": PlatformSecurityCapabilities(
        platform="linux",
        filesystem_isolation=False,
        network_isolation=False,
        process_isolation=True,
        resource_limits=True,
        mechanism="setrlimit + 独立进程组",
        notes=(
            "run_python_sandboxed 使用 POSIX rlimit 与独立进程组限制资源；"
            "未实现 mount namespace / seccomp / network namespace 隔离。"
        ),
    ),
    "darwin": PlatformSecurityCapabilities(
        platform="darwin",
        filesystem_isolation=False,
        network_isolation=False,
        process_isolation=True,
        resource_limits=True,
        mechanism="setrlimit + 独立进程组",
        notes="与 Linux 相同的 rlimit 资源边界；未实现 sandbox-exec/App Sandbox 集成。",
    ),
})


def security_capabilities(platform: str | None = None) -> dict[str, Any]:
    """返回平台安全能力矩阵，供插件中心/诊断如实展示。"""
    key = (platform or ("windows" if os.name == "nt" else "darwin" if sys.platform == "darwin" else "linux")).lower()
    if key not in _CAPABILITY_MATRIX:
        cap = PlatformSecurityCapabilities(
            platform=key,
            filesystem_isolation=False,
            network_isolation=False,
            process_isolation=False,
            resource_limits=False,
            mechanism="plain subprocess",
            notes="未知平台：无插件隔离能力，只能加载显式信任的插件。",
        )
    else:
        cap = _CAPABILITY_MATRIX[key]
    return {
        "platform": cap.platform,
        "capabilities": cap.as_dict(),
        "os_isolation_available": bool(
            cap.filesystem_isolation and cap.network_isolation and cap.process_isolation
        ),
        "in_process_guard": "python-audit-hook",
        "trust_modes": ["first-party", "trusted", "unverified", "isolated"],
    }


def _manifest_identity(manifest: Any) -> dict[str, Any]:
    return {
        "id": str(getattr(manifest, "id", "")),
        "version": str(getattr(manifest, "version", "")),
        "permissions": sorted(map(str, getattr(manifest, "permissions", ()) or ())),
        "capabilities": sorted(map(str, getattr(manifest, "capabilities", ()) or ())),
        "dependencies": {
            str(key): str(value)
            for key, value in dict(getattr(manifest, "dependencies", {}) or {}).items()
        },
    }


def _manifest_digest(manifest: Any) -> str:
    payload = _manifest_identity(manifest)
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


#: 内容摘要方案版本；只有同方案的授权记录才被视为有效（旧 manifest-only 记录自动失效）。
_CONTENT_DIGEST_SCHEME = "plugin-content-1"
_DIGEST_IGNORED_DIRS = frozenset({"__pycache__", ".git", ".mypy_cache", ".pytest_cache", ".ruff_cache"})
_DIGEST_IGNORED_SUFFIXES = frozenset({".pyc", ".pyo"})


def _is_digest_ignored(path: Path, root: Path) -> bool:
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True
    if any(part in _DIGEST_IGNORED_DIRS for part in relative.parts[:-1]):
        return True
    return path.suffix.lower() in _DIGEST_IGNORED_SUFFIXES


def _is_digest_excluded_data_path(path: Path, data_root: Path | None) -> bool:
    """真正属于插件运行期数据目录的文件不参与内容摘要（数据目录是可变状态，不是代码）。"""
    if data_root is None:
        return False
    try:
        path.resolve().relative_to(data_root.resolve())
    except ValueError:
        return False
    return True


def plugin_content_digest(
    manifest: Any,
    plugin_root: str | os.PathLike[str],
    *,
    data_root: str | os.PathLike[str] | None = None,
) -> str:
    """对插件 manifest、依赖与目录内全部代码/资源计算内容摘要。

    与只覆盖 manifest 字段的 :func:`_manifest_digest` 不同，本摘要绑定插件的实际文件：
    任一插件文件被篡改，或依赖声明变化，都会使既有用户授权失效，需要重新授权。

    运行期数据目录由调用方通过 ``data_root`` 显式传入；该目录内的日志/配置/数据库
    等可变状态不属于插件代码，不参与摘要计算。未传时不排除任何目录。
    """
    root = Path(plugin_root)
    if not root.is_dir():
        raise PluginSecurityError(f"插件目录不存在，无法计算内容摘要：{root}")
    data_root_path = Path(data_root) if data_root is not None else None
    hasher = hashlib.sha256()
    hasher.update(_CONTENT_DIGEST_SCHEME.encode("utf-8"))
    hasher.update(b"\x00manifest\x00")
    hasher.update(json.dumps(_manifest_identity(manifest), ensure_ascii=False, sort_keys=True).encode("utf-8"))
    files = sorted(
        (
            path
            for path in root.rglob("*")
            if path.is_file()
            and not _is_digest_ignored(path, root)
            and not _is_digest_excluded_data_path(path, data_root_path)
        ),
        key=lambda path: path.relative_to(root).as_posix(),
    )
    for path in files:
        hasher.update(b"\x00file\x00")
        hasher.update(path.relative_to(root).as_posix().encode("utf-8"))
        hasher.update(b"\x00")
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                hasher.update(chunk)
    return hasher.hexdigest()


@dataclass
class PluginTrustRecord:
    plugin_id: str
    version: str
    digest: str
    granted_by: str
    granted_at: str
    permissions: tuple[str, ...] = ()
    revoked: bool = False
    #: 摘要方案；旧记录缺省为 manifest-only，不再被内容校验接受。
    digest_version: str = "manifest-1"

    def as_dict(self) -> dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "version": self.version,
            "digest": self.digest,
            "digest_version": self.digest_version,
            "granted_by": self.granted_by,
            "granted_at": self.granted_at,
            "permissions": list(self.permissions),
            "revoked": self.revoked,
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "PluginTrustRecord":
        return cls(
            plugin_id=str(payload.get("plugin_id") or ""),
            version=str(payload.get("version") or ""),
            digest=str(payload.get("digest") or ""),
            granted_by=str(payload.get("granted_by") or ""),
            granted_at=str(payload.get("granted_at") or ""),
            permissions=tuple(map(str, payload.get("permissions") or [])),
            revoked=bool(payload.get("revoked", False)),
            digest_version=str(payload.get("digest_version") or "manifest-1"),
        )


class PluginTrustStore:
    """持久化用户授权：按插件内容摘要（manifest + 代码/资源）匹配，内容变化自动失效。"""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)
        self._records: dict[str, PluginTrustRecord] = {}
        self._load()

    def _load(self) -> None:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            self._records = {}
            return
        items = payload.get("plugins") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            self._records = {}
            return
        self._records = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            record = PluginTrustRecord.from_payload(item)
            if record.plugin_id:
                self._records[record.plugin_id] = record

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(
            json.dumps(
                {"schema": "netlab-plugin-trust/1", "plugins": [r.as_dict() for r in self._records.values()]},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, self.path)

    def get(self, plugin_id: str) -> PluginTrustRecord | None:
        return self._records.get(str(plugin_id))

    def is_granted(
        self,
        manifest: Any,
        plugin_root: str | os.PathLike[str],
        *,
        data_root: str | os.PathLike[str] | None = None,
    ) -> bool:
        """校验授权记录是否覆盖当前插件代码/依赖（内容摘要一致且未撤销）。

        旧版 ``manifest-1`` 授权在 manifest 摘要仍匹配时一次性升级为内容摘要，
        这样升级到内容摘要方案不会让既有插件全部失效；文件此后若被改动仍会被拒绝。
        """
        record = self.get(str(getattr(manifest, "id", "")))
        if record is None or record.revoked:
            return False
        if record.digest_version != _CONTENT_DIGEST_SCHEME:
            return self._migrate_legacy_grant(manifest, plugin_root, record, data_root=data_root)
        if record.version != str(getattr(manifest, "version", "")):
            return False
        try:
            digest = plugin_content_digest(manifest, plugin_root, data_root=data_root)
        except PluginSecurityError:
            return False
        return record.digest == digest

    def _migrate_legacy_grant(
        self,
        manifest: Any,
        plugin_root: str | os.PathLike[str],
        record: PluginTrustRecord,
        *,
        data_root: str | os.PathLike[str] | None = None,
    ) -> bool:
        """把旧 manifest-only 授权升级为内容摘要授权（仅当 manifest 摘要匹配）。"""
        if record.digest_version != "manifest-1":
            return False
        if record.version != str(getattr(manifest, "version", "")):
            return False
        try:
            if record.digest != _manifest_digest(manifest):
                return False
            digest = plugin_content_digest(manifest, plugin_root, data_root=data_root)
        except PluginSecurityError:
            return False
        record.digest = digest
        record.digest_version = _CONTENT_DIGEST_SCHEME
        self._save()
        return True

    def grant(
        self,
        manifest: Any,
        *,
        plugin_root: str | os.PathLike[str],
        granted_by: str = "user",
        data_root: str | os.PathLike[str] | None = None,
    ) -> PluginTrustRecord:
        record = PluginTrustRecord(
            plugin_id=str(getattr(manifest, "id", "")),
            version=str(getattr(manifest, "version", "")),
            digest=plugin_content_digest(manifest, plugin_root, data_root=data_root),
            granted_by=str(granted_by or "user"),
            granted_at=datetime.now(timezone.utc).isoformat(),
            permissions=tuple(map(str, getattr(manifest, "permissions", ()) or ())),
            digest_version=_CONTENT_DIGEST_SCHEME,
        )
        self._records[record.plugin_id] = record
        self._save()
        return record

    def revoke(self, plugin_id: str) -> bool:
        record = self._records.get(str(plugin_id))
        if record is None:
            return False
        record.revoked = True
        self._save()
        return True


@dataclass(frozen=True)
class PluginSecurityDecision:
    allowed: bool
    mode: str
    trust: str
    reasons: tuple[str, ...] = ()
    capabilities: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "mode": self.mode,
            "trust": self.trust,
            "reasons": list(self.reasons),
            "capabilities": self.capabilities,
        }


_FIRST_PARTY_ROOTS: tuple[Path, ...] = (
    Path(__file__).resolve().parents[2] / "extensions" / "plugins",
    Path(__file__).resolve().parents[1] / "_bundled" / "extensions" / "plugins",
)


@dataclass
class PluginSecurityPolicy:
    """插件加载策略；默认拒绝未验证插件。旧宿主兼容必须显式 opt-in。"""

    allow_unverified: bool = False
    trust_store: PluginTrustStore | None = None
    first_party_roots: tuple[Path, ...] = _FIRST_PARTY_ROOTS
    enforce_runtime_guard: bool = True

    def evaluate(
        self,
        manifest: Any,
        plugin_path: str | os.PathLike[str],
        *,
        data_root: str | os.PathLike[str] | None = None,
    ) -> PluginSecurityDecision:
        trust = str(getattr(manifest, "trust", "unverified") or "unverified").strip().lower()
        path = Path(plugin_path).resolve()
        caps = security_capabilities()

        if trust == "isolated":
            if not caps["os_isolation_available"]:
                return PluginSecurityDecision(
                    allowed=False,
                    mode="os-isolated",
                    trust=trust,
                    reasons=(
                        "插件声明 isolated 模式，但当前平台没有可靠的文件系统/网络/进程隔离实现；"
                        "已按安全策略拒绝加载，未降级为宿主用户全权限执行。",
                    ),
                    capabilities=caps["capabilities"],
                )
            return PluginSecurityDecision(allowed=True, mode="os-isolated", trust=trust, capabilities=caps["capabilities"])

        if trust == "first-party":
            for root in self.first_party_roots:
                try:
                    if path == root.resolve() or root.resolve() in path.parents:
                        return PluginSecurityDecision(
                            allowed=True,
                            mode="in-process-guarded",
                            trust=trust,
                            reasons=("随宿主分发的第一方插件。",),
                            capabilities=caps["capabilities"],
                        )
                except OSError:
                    continue
            return PluginSecurityDecision(
                allowed=False,
                mode="in-process-guarded",
                trust=trust,
                reasons=("声明 first-party 的插件不在宿主可信目录内，拒绝加载。",),
                capabilities=caps["capabilities"],
            )

        if trust == "trusted":
            store = self.trust_store
            if store is not None and store.is_granted(manifest, plugin_path, data_root=data_root):
                return PluginSecurityDecision(
                    allowed=True,
                    mode="in-process-guarded",
                    trust=trust,
                    reasons=("用户在插件中心显式授权。",),
                    capabilities=caps["capabilities"],
                )
            return PluginSecurityDecision(
                allowed=False,
                mode="in-process-guarded",
                trust=trust,
                reasons=("第三方插件缺少有效的用户授权记录（版本或权限变化后需重新授权）。",),
                capabilities=caps["capabilities"],
            )

        if trust == "unverified":
            if self.allow_unverified:
                return PluginSecurityDecision(
                    allowed=True,
                    mode="in-process-guarded",
                    trust=trust,
                    reasons=("宿主使用 legacy 兼容策略，允许未验证插件（仅限测试/旧部署）。",),
                    capabilities=caps["capabilities"],
                )
            return PluginSecurityDecision(
                allowed=False,
                mode="in-process-guarded",
                trust=trust,
                reasons=("插件未声明 trust，生产策略拒绝未验证插件；请在插件中心显式授权。",),
                capabilities=caps["capabilities"],
            )

        return PluginSecurityDecision(
            allowed=False,
            mode="unknown",
            trust=trust,
            reasons=(f"未知 trust 值：{trust}",),
            capabilities=caps["capabilities"],
        )


@dataclass
class PluginSecurityContext:
    plugin_id: str
    plugin_root: str
    data_root: str
    permissions: frozenset[str]
    mode: str = "in-process-guarded"
    _plugin_root_norm: str = field(init=False, repr=False, default="")
    _data_root_norm: str = field(init=False, repr=False, default="")

    def __post_init__(self) -> None:
        self._plugin_root_norm = _norm(self.plugin_root)
        self._data_root_norm = _norm(self.data_root)

    @property
    def roots(self) -> tuple[str, ...]:
        return (self.plugin_root, self.data_root)


_STATE = threading.local()
_AUDIT_INSTALLED = False
_AUDIT_BUSY = threading.local()


def _registry() -> tuple[dict[str, list[PluginSecurityContext]], threading.RLock]:
    contexts = getattr(_STATE, "contexts", None)
    if contexts is None:
        contexts = {}
        _STATE.contexts = contexts
        _STATE.lock = threading.RLock()
    return contexts, _STATE.lock


def _norm(path: Any) -> str:
    try:
        return os.path.normcase(os.path.abspath(os.fspath(path)))
    except (TypeError, ValueError):
        return ""


def _is_within(path: str, root: str) -> bool:
    if not path or not root:
        return False
    root = root.rstrip("\\/")
    path = path.rstrip("\\/")
    return path == root or path.startswith(root + os.sep)


def _caller_context() -> PluginSecurityContext | None:
    """若当前调用栈含插件目录下的代码帧，返回其安全上下文。

    导入机制自身会打开 stdlib/site-packages 文件；这类 open 由 importlib
    帧发起，不应算作插件越权，因此遇到 importlib._bootstrap 帧直接放行。
    """
    contexts, lock = _registry()
    if not contexts:
        return None
    with lock:
        snapshot = [context for items in contexts.values() for context in items]
    try:
        frame = sys._getframe(1)
    except ValueError:
        return None
    seen = 0
    while frame is not None and seen < 40:
        filename = _norm(frame.f_code.co_filename)
        if filename:
            if "importlib" in filename and "_bootstrap" in filename:
                return None
            for context in snapshot:
                if _is_within(filename, context._plugin_root_norm):
                    return context
        frame = frame.f_back
        seen += 1
    return None


def _deny(context: PluginSecurityContext, action: str, detail: str = "") -> None:
    suffix = f" ({detail})" if detail else ""
    raise PermissionError(f"[plugin-security] 插件 {context.plugin_id} 无权{action}{suffix}")


def _open_flags_write(flags: int) -> bool:
    return bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC))


def _audit_hook(event: str, args: tuple[Any, ...]) -> None:
    if getattr(_AUDIT_BUSY, "active", False):
        return
    _AUDIT_BUSY.active = True
    try:
        context = _caller_context()
        if context is None:
            return
        if event == "open":
            path = args[0] if args else ""
            if isinstance(path, int):
                return
            target = _norm(path)
            mode = str(args[1] or "") if len(args) > 1 and args[1] is not None else ""
            flags = int(args[2] or 0) if len(args) > 2 and isinstance(args[2], int) else 0
            writing = ("w" in mode or "a" in mode or "x" in mode or "+" in mode or _open_flags_write(flags))
            allowed_root = _is_within(target, context._plugin_root_norm) or _is_within(
                target, context._data_root_norm
            )
            if allowed_root:
                return
            if writing and "filesystem:write" in context.permissions:
                return
            if not writing and "filesystem:read" in context.permissions:
                return
            _deny(context, "访问文件", target)
        elif event in {"os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.chmod", "os.chown", "os.truncate"}:
            target = _norm(args[0] if args else "")
            if any(_is_within(target, _norm(root)) for root in context.roots):
                return
            if "filesystem:write" in context.permissions:
                return
            _deny(context, "修改文件系统", target)
        elif event in {"socket.__new__", "socket.connect", "socket.bind", "socket.getaddrinfo"}:
            if "network:outbound" in context.permissions or "network:listen" in context.permissions:
                return
            _deny(context, "使用网络")
        elif event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn"}:
            if "subprocess:spawn" in context.permissions:
                return
            _deny(context, "启动子进程")
        elif event.startswith("ctypes."):
            _deny(context, "调用原生代码/绕过安全检查")
        elif event in {"winreg.OpenKey", "winreg.CreateKey"}:
            _deny(context, "访问 Windows 注册表")
        elif event == "import":
            module = str(args[0] if args else "")
            if module.split(".", 1)[0] in {"ctypes", "cffi"}:
                _deny(context, "导入原生扩展模块", module)
    finally:
        _AUDIT_BUSY.active = False


def _install_audit_hook() -> None:
    global _AUDIT_INSTALLED
    if _AUDIT_INSTALLED:
        return
    sys.addaudithook(_audit_hook)
    _AUDIT_INSTALLED = True


def register_plugin_security(context: PluginSecurityContext) -> None:
    """注册插件目录的安全上下文；插件代码帧此后受到审计守卫约束。"""
    _install_audit_hook()
    root = _norm(context.plugin_root)
    contexts, lock = _registry()
    with lock:
        contexts.setdefault(root, [])
        contexts[root] = [c for c in contexts[root] if c.plugin_id != context.plugin_id]
        contexts[root].append(context)


def unregister_plugin_security(context: PluginSecurityContext) -> None:
    root = _norm(context.plugin_root)
    registry, lock = _registry()
    with lock:
        items = registry.get(root)
        if not items:
            return
        remaining = [c for c in items if c.plugin_id != context.plugin_id]
        if remaining:
            registry[root] = remaining
        else:
            registry.pop(root, None)


def audit_guard_ready() -> bool:
    return _AUDIT_INSTALLED


__all__ = [
    "PluginSecurityError",
    "PlatformSecurityCapabilities",
    "security_capabilities",
    "PluginTrustRecord",
    "PluginTrustStore",
    "PluginSecurityDecision",
    "PluginSecurityPolicy",
    "PluginSecurityContext",
    "register_plugin_security",
    "unregister_plugin_security",
    "audit_guard_ready",
    "_manifest_digest",
]
