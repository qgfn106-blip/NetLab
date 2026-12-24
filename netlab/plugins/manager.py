"""R40 插件包加载器（plugin_api v1，兼容 v2 声明）。

边界：插件加载受 :mod:`netlab.plugins.security` 的信任策略与运行时审计守卫约束。
这里负责 manifest 校验、安全策略评估、依赖拓扑、入口执行、能力校验、
注册表安装/卸载与状态展示；不自动下载插件，也不替换内置 signal/circuit/vector 引擎。
"""

from __future__ import annotations

import contextvars
import importlib.util
import json
import logging
import os
import re
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from .. import __version__ as HOST_VERSION
from ..plugin_api._version import parse_plugin_api
from ..plugin_api.v1 import (
    AnalysisSpec,
    ComputeSpec as V1ComputeSpec,
    DataFormatSpec,
    ElementSpec as V1ElementSpec,
    EngineSpec,
    MethodSpec as V1MethodSpec,
    PanelSpec,
    PluginContext,
    TemplateSpec,
    VisualSpec,
)
from ..plugin_api.v2 import (
    ComponentSpec as V2ComponentSpec,
    DomainSpec as V2DomainSpec,
    EquationProviderSpec as V2EquationProviderSpec,
    PluginContextV2,
    PortTypeSpec as V2PortTypeSpec,
    SolverSpec as V2SolverSpec,
)
from ..core.compute.computes import COMPUTE_SPECS, ComputeSpec
from ..core.compute.methods import METHOD_SPECS, MethodSpec
from ..core.compute.nodal import ELEMENT_SPECS, ElementSpec
from ..core.compute.analysis_plugins import (
    register_analysis,
    unregister_analysis,
)
from ..core.model.engine_registry import (
    EngineRegistry,
    default_engine_registry,
)
from .plugin_facade import PluginFacade
from .permissions import PermissionPolicy
from .security import (
    PluginSecurityContext,
    PluginSecurityError,
    PluginSecurityPolicy,
    register_plugin_security,
    unregister_plugin_security,
)
from ..core.common.limits import ValidationError
from ..core.semver import SEMVER_RE, parse_semver, satisfies

logger = logging.getLogger("netlab.plugins")


def _resolve_plugin_root() -> Path:
    override = os.environ.get("NETLAB_PLUGIN_DIR")
    if override:
        return Path(override)
    package_root = Path(__file__).resolve().parents[2]
    source = package_root / "extensions" / "plugins"
    bundled = Path(__file__).resolve().parents[1] / "_bundled" / "extensions" / "plugins"
    if source.is_dir() or not bundled.is_dir():
        return source
    return bundled


def _resolve_plugin_data_root() -> Path:
    override = os.environ.get("NETLAB_PLUGIN_DATA_DIR")
    if override:
        return Path(override)
    package_root = Path(__file__).resolve().parents[2]
    source = package_root / "extensions" / "plugin_data"
    if (package_root / "extensions").is_dir():
        return source
    return Path.home() / ".netlab" / "plugin_data"


PLUGIN_ROOT = _resolve_plugin_root()
PLUGIN_DATA_ROOT = _resolve_plugin_data_root()
LOCKFILE_NAME = "plugins_state.json"
MAX_MANIFEST_BYTES = 200_000
ID_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
# D7：这些插件是 NetLab 主流程的硬前置（分析工作台依赖 PlotKit），
# 不允许用户禁用；旧状态文件里的遗留禁用记录在加载时清除。
REQUIRED_PLUGIN_IDS = frozenset({"netlab.plotkit"})
CAPABILITIES = {
    "compute",
    "method",
    "element",
    "analysis",
    "data_io",
    "panel",
    "template",
    "engine",
    "visual",
    # P4 / plugin_api 2.0 声明式注册协议
    "domain",
    "component",
    "port_type",
    "equation_provider",
    "solver",
}
_PLUGIN_LOCK = threading.RLock()


def _parse_semver(value: str) -> tuple[int, int, int]:
    return parse_semver(value)


def _compare(left: tuple[int, int, int], right: tuple[int, int, int]) -> int:
    return (left > right) - (left < right)


def version_satisfies(version: str, expression: str) -> bool:
    """严格版本范围匹配；非法表达式抛 ValueError（N-09）。"""
    return satisfies(version, expression)


@dataclass
class PluginManifest:
    schema: str
    id: str
    name: str
    version: str
    plugin_api: str
    netlab: str
    entry: str
    author: str = ""
    description: str = ""
    capabilities: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ()
    dependencies: dict[str, str] = field(default_factory=dict)
    #: first-party / trusted / unverified / isolated；隔离模式必须有真实 OS 能力。
    trust: str = "unverified"

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "PluginManifest":
        if not isinstance(payload, dict):
            raise ValidationError("plugin.json 必须是对象")
        if payload.get("schema") != "netlab-plugin/1":
            raise ValidationError("plugin.json schema 必须是 netlab-plugin/1")
        plugin_id = str(payload.get("id") or "").strip()
        if not ID_RE.match(plugin_id):
            raise ValidationError("插件 id 必须是反向域名风格，例如 com.example.power")
        version = str(payload.get("version") or "").strip()
        _parse_semver(version)
        from ..plugin_api._version import SUPPORTED_PLUGIN_API_MAJORS, is_supported_plugin_api

        api = str(payload.get("plugin_api") or "").strip()
        if not is_supported_plugin_api(api):
            supported = " 或 ".join(map(str, SUPPORTED_PLUGIN_API_MAJORS))
            raise ValidationError(f"plugin_api 主版本必须为 {supported}")
        capabilities = payload.get("capabilities") or []
        if not isinstance(capabilities, list) or not capabilities:
            raise ValidationError("capabilities 必须是非空数组")
        unknown = set(map(str, capabilities)) - CAPABILITIES
        if unknown:
            raise ValidationError(f"未知插件能力：{', '.join(sorted(unknown))}")
        deps = payload.get("dependencies") or {}
        if not isinstance(deps, dict):
            raise ValidationError("dependencies 必须是对象")
        entry = str(payload.get("entry") or "").strip()
        if ":" not in entry:
            raise ValidationError("entry 必须是 module:function")
        trust = str(payload.get("trust") or "unverified").strip().lower()
        if trust not in {"first-party", "trusted", "unverified", "isolated"}:
            raise ValidationError("trust 必须是 first-party/trusted/unverified/isolated")
        return cls(
            schema="netlab-plugin/1",
            id=plugin_id,
            name=str(payload.get("name") or plugin_id),
            version=version,
            plugin_api=api,
            netlab=str(payload.get("netlab") or ""),
            entry=entry,
            author=str(payload.get("author") or ""),
            description=str(payload.get("description") or ""),
            capabilities=tuple(map(str, capabilities)),
            permissions=tuple(map(str, payload.get("permissions") or [])),
            dependencies={str(key): str(value) for key, value in deps.items()},
            trust=trust,
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "plugin_api": self.plugin_api,
            "netlab": self.netlab,
            "entry": self.entry,
            "author": self.author,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "permissions": list(self.permissions),
            "dependencies": dict(self.dependencies),
            "trust": self.trust,
        }


@dataclass
class PluginRecord:
    manifest: PluginManifest
    path: Path
    status: str = "discovered"
    error: str = ""
    registered: dict[str, list[str]] = field(default_factory=dict)
    loaded_at: str = ""
    stale: bool = False
    security: dict[str, Any] = field(default_factory=dict)
    security_context: PluginSecurityContext | None = field(default=None, repr=False)

    def summary(self) -> dict[str, Any]:
        return {
            **self.manifest.to_payload(),
            "path": str(self.path),
            "status": self.status,
            "error": self.error,
            "registered": {key: list(value) for key, value in self.registered.items()},
            "loaded_at": self.loaded_at,
            "stale": self.stale,
            "security": dict(self.security),
        }


def _import_plugin_module(manifest: PluginManifest, plugin_dir: Path) -> ModuleType:
    module_name, _, function_name = manifest.entry.partition(":")
    if not module_name or not function_name:
        raise ValidationError("entry 必须是 module:function")
    relative = module_name.replace(".", "/")
    candidates = [plugin_dir / f"{relative}.py", plugin_dir / relative / "__init__.py"]
    path = next((candidate for candidate in candidates if candidate.is_file()), None)
    if path is None:
        raise ValidationError(f"找不到插件入口模块：{module_name}")
    full_name = f"netlab_plugin_{manifest.id.replace('.', '_')}_{abs(hash(str(path))) & 0xFFFF:x}"
    spec = importlib.util.spec_from_file_location(full_name, path)
    if spec is None or spec.loader is None:
        raise ValidationError(f"无法加载插件模块：{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(full_name, None)
        raise
    function = getattr(module, function_name, None)
    if not callable(function):
        raise ValidationError(f"插件入口不是函数：{manifest.entry}")
    return module


def _qualify(plugin_id: str, kind: str) -> str:
    kind = str(kind or "").strip()
    if not kind:
        raise ValidationError("插件注册项 kind 不能为空")
    prefix = f"{plugin_id}."
    if kind.startswith(prefix):
        return kind
    if "." in kind and not kind.startswith("plugin."):
        return kind
    return prefix + kind.lstrip(".")


class PluginManager:
    def __init__(
        self,
        root: str | Path | None = None,
        *,
        data_root: str | Path | None = None,
        host_version: str | None = None,
        engine_registry: EngineRegistry | None = None,
        permission_policy: PermissionPolicy | None = None,
        security_policy: PluginSecurityPolicy | None = None,
    ):
        self.root = Path(root or os.environ.get("NETLAB_PLUGIN_ROOT") or PLUGIN_ROOT)
        self.data_root = Path(
            data_root or os.environ.get("NETLAB_PLUGIN_DATA_ROOT") or PLUGIN_DATA_ROOT
        )
        self.host_version = host_version or HOST_VERSION
        #: 项目级容器可注入独立注册表；默认绑定进程级注册表。
        self.engine_registry = engine_registry or default_engine_registry()
        self.permission_policy = permission_policy or PermissionPolicy()
        self.security_policy = security_policy or PluginSecurityPolicy()
        self._records: dict[str, PluginRecord] = {}
        self._disabled: set[str] = set()
        self._modules: dict[str, ModuleType] = {}
        self.data_formats: dict[str, DataFormatSpec] = {}
        self.panels: dict[str, PanelSpec] = {}
        self.templates: dict[str, TemplateSpec] = {}
        self.visuals: dict[str, VisualSpec] = {}
        #: plugin_api 2.0 声明式注册表（插件卸载时按记录逆序清理）。
        self.domains: dict[str, Any] = {}
        self.components: dict[str, Any] = {}
        self.port_types: dict[str, Any] = {}
        self.equation_providers: dict[str, Any] = {}
        self.solvers: dict[str, Any] = {}
        self._lock_path = self.root / LOCKFILE_NAME
        self._load_state()

    @property
    def lock_path(self) -> Path:
        """插件锁文件路径（插件中心诊断等公开查询使用，避免访问私有字段）。"""
        return self._lock_path

    def capability_catalog(self) -> dict[str, Any]:
        """给前端 catalog 的插件能力摘要（面板/视觉/数据格式 + v2 领域/组件/端口/方程/求解器）。"""
        return {
            "panels": [
                {
                    "id": key,
                    "title": getattr(spec, "title", key),
                    "slot": getattr(spec, "slot", ""),
                }
                for key, spec in self.panels.items()
            ],
            "visuals": [
                {
                    "kind": key,
                    "label": getattr(spec, "label", key),
                    "icon": getattr(spec, "icon", ""),
                }
                for key, spec in self.visuals.items()
            ],
            "data_formats": [
                {"kind": key, "label": getattr(spec, "label", key)}
                for key, spec in self.data_formats.items()
            ],
            "domains": [
                {
                    "id": key,
                    "label": getattr(spec, "label", key),
                    "quantities": list(getattr(spec, "quantities", ()) or ()),
                    "version": getattr(spec, "version", ""),
                }
                for key, spec in self.domains.items()
            ],
            "components": [
                {
                    "kind": key,
                    "label": getattr(spec, "label", key),
                    "domain": getattr(spec, "domain", ""),
                    "equation_provider": getattr(spec, "equation_provider", ""),
                }
                for key, spec in self.components.items()
            ],
            "port_types": [
                {
                    "name": key,
                    "label": getattr(spec, "label", key),
                    "domain": getattr(spec, "domain", ""),
                    "unit": getattr(spec, "unit", ""),
                    "dimension": getattr(spec, "dimension", ""),
                    "physical_quantity": getattr(spec, "physical_quantity", ""),
                }
                for key, spec in self.port_types.items()
            ],
            "equation_providers": [
                {
                    "name": key,
                    "label": getattr(spec, "label", key),
                    "modes": list(getattr(spec, "modes", ()) or ()),
                    "version": getattr(spec, "version", ""),
                }
                for key, spec in self.equation_providers.items()
            ],
            "solvers": [
                {
                    "kind": key,
                    "label": getattr(spec, "label", key),
                    "linear": bool(getattr(spec, "linear", True)),
                }
                for key, spec in self.solvers.items()
            ],
        }

    def _load_state(self) -> None:
        try:
            payload = json.loads(self._lock_path.read_text(encoding="utf-8"))
            self._disabled = set(map(str, payload.get("disabled") or []))
        except (OSError, ValueError, TypeError):
            self._disabled = set()
        # 必需插件不允许禁用：清掉历史遗留的禁用记录，避免升级后静默缺失。
        self._disabled -= REQUIRED_PLUGIN_IDS

    def _save_state(self) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            self._lock_path.write_text(
                json.dumps(
                    {"disabled": sorted(self._disabled)}, ensure_ascii=False, indent=2
                )
                + "\n",
                encoding="utf-8",
            )
        except OSError:
            logger.exception("无法保存插件状态")

    def _read_manifest(self, path: Path) -> PluginManifest:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            raise ValidationError("plugin.json 超过 200 KB")
        return PluginManifest.from_payload(json.loads(path.read_text(encoding="utf-8")))

    def scan(self, *, load: bool = True) -> list[dict[str, Any]]:
        """扫描插件目录；load=True 时按依赖顺序加载所有未禁用插件。"""
        with _PLUGIN_LOCK:
            discovered: dict[str, PluginRecord] = {}
            if self.root.is_dir():
                for directory in sorted(self.root.iterdir()):
                    if not directory.is_dir() or directory.name.startswith("."):
                        continue
                    manifest_path = directory / "plugin.json"
                    if not manifest_path.is_file():
                        continue
                    try:
                        manifest = self._read_manifest(manifest_path)
                        if manifest.id != directory.name:
                            raise ValidationError("插件目录名必须等于 manifest id")
                        record = PluginRecord(manifest=manifest, path=directory)
                        decision = self.security_policy.evaluate(
                            manifest, directory, data_root=self.data_root / manifest.id
                        )
                        record.security = decision.as_dict()
                        if not decision.allowed:
                            record.status = "blocked"
                            record.error = "；".join(decision.reasons) or "插件安全策略拒绝加载"
                        elif not version_satisfies(self.host_version, manifest.netlab):
                            record.status = "incompatible"
                            record.error = f"需要 netlab {manifest.netlab}，当前 {self.host_version}"
                        elif manifest.id in self._disabled:
                            record.status = "disabled"
                        discovered[manifest.id] = record
                    except Exception as exc:
                        record = PluginRecord(
                            manifest=PluginManifest(
                                schema="netlab-plugin/1",
                                id=directory.name,
                                name=directory.name,
                                version="0.0.0",
                                plugin_api="1.0",
                                netlab="",
                                entry="",
                            ),
                            path=directory,
                            status="error",
                            error=str(exc),
                        )
                        discovered[directory.name] = record
            merged: dict[str, PluginRecord] = {}
            for pid, new_rec in discovered.items():
                old = self._records.get(pid)
                # D-B2-03-1：只有新记录是正常 discovered 时才沿用旧对象（可标 stale）；
                # 新记录为 disabled/incompatible/error 时，若旧记录已加载须先撤销注册再采纳新状态，
                # 否则禁用不生效、版本不满足时全局注册表残留（违背零残留）。
                if (
                    old is not None
                    and old.status in ("loaded", "disabled")
                    and new_rec.status == "discovered"
                ):
                    if old.manifest.version != new_rec.manifest.version:
                        old.stale = True
                    merged[pid] = old
                else:
                    if old is not None and old.status == "loaded":
                        try:
                            self._unload_record(old)
                        except Exception:
                            logger.exception("插件卸载失败：%s", pid)
                    merged[pid] = new_rec
            for pid, old in list(self._records.items()):
                if pid not in discovered and old.status == "loaded":
                    try:
                        self._unload_record(old)
                    except Exception:
                        logger.exception("插件卸载失败：%s", pid)
            self._records = merged
            if load:
                self._load_available()
            return [record.summary() for record in self._records.values()]

    def _topological(self) -> list[PluginRecord]:
        ordered: list[PluginRecord] = []
        visiting: set[str] = set()
        done: set[str] = set()

        def visit(plugin_id: str) -> None:
            if plugin_id in done:
                return
            if plugin_id in visiting:
                raise ValidationError(f"插件依赖存在环：{plugin_id}")
            record = self._records.get(plugin_id)
            if record is None:
                raise ValidationError(f"缺少依赖插件：{plugin_id}")
            visiting.add(plugin_id)
            for dep in record.manifest.dependencies:
                visit(dep)
            visiting.remove(plugin_id)
            done.add(plugin_id)
            ordered.append(record)

        for plugin_id in sorted(self._records):
            visit(plugin_id)
        return ordered

    def _load_available(self) -> None:
        try:
            ordered = self._topological()
        except Exception as exc:
            for record in self._records.values():
                if record.status == "discovered":
                    record.status = "error"
                    record.error = str(exc)
            return
        for record in ordered:
            if record.status in ("error", "incompatible", "disabled"):
                continue
            if record.status == "loaded":
                continue
            try:
                self._load_record(record)
            except Exception as exc:
                record.status = "error"
                record.error = str(exc)
                logger.exception("插件加载失败：%s", record.manifest.id)

    def _load_record(self, record: PluginRecord) -> None:
        manifest = record.manifest
        # 权限闸门：manifest 声明未授权/未登记权限时拒绝执行插件代码。
        self.permission_policy.validate(manifest.permissions)
        decision = self.security_policy.evaluate(
            manifest, record.path, data_root=self.data_root / manifest.id
        )
        record.security = decision.as_dict()
        if not decision.allowed:
            raise PluginSecurityError("；".join(decision.reasons) or "插件安全策略拒绝加载")
        for dep_id, dep_range in manifest.dependencies.items():
            dependency = self._records.get(dep_id)
            if dependency is None or dependency.status != "loaded":
                raise ValidationError(f"依赖插件未加载：{dep_id}")
            if not version_satisfies(dependency.manifest.version, dep_range):
                raise ValidationError(f"依赖版本不满足：{dep_id} {dep_range}")
        plugin_data_dir = self.data_root / manifest.id
        plugin_data_dir.mkdir(parents=True, exist_ok=True)
        security_context = PluginSecurityContext(
            plugin_id=manifest.id,
            plugin_root=str(record.path),
            data_root=str(plugin_data_dir),
            permissions=frozenset(map(str, manifest.permissions)),
            mode=decision.mode,
        )
        record.security_context = security_context
        register_plugin_security(security_context)
        try:
            module = _import_plugin_module(manifest, record.path)
            api_major = int(str(manifest.plugin_api).split(".", 1)[0] or "1")
            context_cls = PluginContextV2 if api_major >= 2 else PluginContext
            context = context_cls(
                manifest.id,
                record.path,
                self.data_root / manifest.id,
                manifest=manifest,
                logger=logging.getLogger(f"netlab.plugin.{manifest.id}"),
            )
            context.facade = PluginFacade(
                manifest.id,
                manifest.capabilities,
                sink=lambda capability, spec: context.registrations.append((capability, spec)),
            )
            function_name = manifest.entry.split(":", 1)[1]
            function = getattr(module, function_name)
            function(context)
            for capability, spec in context.registrations:
                if capability not in manifest.capabilities:
                    raise ValidationError(f"插件未声明能力 {capability}")
                self._install(record, capability, spec)
            self._modules[manifest.id] = module
        except Exception as exc:
            # REM-B2-03：事务回滚——撤销已装能力/模块，置 error 后 re-raise。
            self._rollback_record(record, exc)
            raise
        record.status = "loaded"
        record.error = ""
        import time

        record.loaded_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")

    def _release_security(self, record: PluginRecord) -> None:
        context = getattr(record, "security_context", None)
        if context is not None:
            unregister_plugin_security(context)
            record.security_context = None

    def _rollback_record(self, record: PluginRecord, exc: BaseException) -> None:
        """REM-B2-03：撤销该插件已安装的全部能力与模块，置 error（不被 _unload_record 尾状态覆盖）。"""
        self._release_security(record)
        for capability, kinds in list(record.registered.items()):
            for kind in kinds:
                try:
                    if capability == "compute":
                        COMPUTE_SPECS.pop(kind, None)
                    elif capability == "method":
                        METHOD_SPECS.pop(kind, None)
                    elif capability == "analysis":
                        unregister_analysis(kind)
                    elif capability == "element":
                        ELEMENT_SPECS.pop(kind, None)
                    elif capability == "data_io":
                        self.data_formats.pop(kind, None)
                    elif capability == "panel":
                        self.panels.pop(kind, None)
                    elif capability == "template":
                        self.templates.pop(kind, None)
                    elif capability == "visual":
                        self.visuals.pop(kind, None)
                    elif capability == "engine":
                        self.engine_registry.unregister(kind)
                    elif capability == "domain":
                        self.domains.pop(kind, None)
                    elif capability == "component":
                        self.components.pop(kind, None)
                    elif capability == "port_type":
                        self.port_types.pop(kind, None)
                    elif capability == "equation_provider":
                        self.equation_providers.pop(kind, None)
                    elif capability == "solver":
                        self.solvers.pop(kind, None)
                except Exception:  # 撤销须容错幂等
                    logger.exception("回滚能力失败：%s/%s", capability, kind)
        record.registered.clear()
        pid = record.manifest.id
        for name in [
            name for name in sys.modules
            if name.startswith("netlab_plugin_") and pid.replace(".", "_") in name
        ]:
            sys.modules.pop(name, None)
        self._modules.pop(pid, None)
        record.status = "error"
        record.error = str(exc)

    def _install(self, record: PluginRecord, capability: str, spec: Any) -> None:
        plugin_id = record.manifest.id
        kind = ""
        if capability != "engine":
            if capability in ("port_type", "equation_provider"):
                raw_kind = (
                    getattr(spec, "name", None)
                    or getattr(spec, "kind", None)
                    or getattr(spec, "id", "")
                )
            else:
                raw_kind = getattr(spec, "kind", None) or getattr(spec, "id", "")
            kind = _qualify(plugin_id, raw_kind)
        if capability == "compute":
            if not isinstance(spec, V1ComputeSpec):
                raise ValidationError("compute 注册项必须是 ComputeSpec")
            if kind in COMPUTE_SPECS:
                raise ValidationError(f"节点类型已存在：{kind}")
            COMPUTE_SPECS[kind] = ComputeSpec(
                kind=kind,
                label=spec.label,
                group=spec.group,
                description=spec.description,
                params=tuple(spec.params),
                factory=spec.factory,
                outputs=tuple(spec.outputs),
                notes=spec.notes,
                formula=spec.formula,
                source=plugin_id,
                editable=True,
                builtin=False,
            )
        elif capability == "method":
            if not isinstance(spec, V1MethodSpec):
                raise ValidationError("method 注册项必须是 MethodSpec")
            if kind in METHOD_SPECS:
                raise ValidationError(f"连接函数已存在：{kind}")
            METHOD_SPECS[kind] = MethodSpec(
                kind=kind,
                label=spec.label,
                group=spec.group,
                description=spec.description,
                params=tuple(spec.params),
                factory=spec.factory,
                outputs=tuple(spec.outputs),
                notes=spec.notes,
                formula=spec.formula,
                source=plugin_id,
                editable=True,
                builtin=False,
            )
        elif capability == "element":
            if not isinstance(spec, V1ElementSpec):
                raise ValidationError("element 注册项必须是 ElementSpec")
            if kind in ELEMENT_SPECS:
                raise ValidationError(f"元件类型已存在：{kind}")
            ELEMENT_SPECS[kind] = ElementSpec(
                kind=kind,
                label=spec.label,
                description=spec.description,
                params=tuple(spec.params),
                cls=spec.element_cls,
                notes=spec.notes,
                group=spec.group,
                formula=spec.formula,
                source=plugin_id,
                editable=True,
                builtin=False,
                pins=tuple(spec.pins),
            )
        elif capability == "analysis":
            if not isinstance(spec, AnalysisSpec):
                raise ValidationError("analysis 注册项必须是 AnalysisSpec")
            spec = AnalysisSpec(
                kind=kind,
                label=spec.label,
                description=spec.description,
                params=tuple(spec.params),
                modes=tuple(spec.modes),
                run=spec.run,
            )
            register_analysis(spec, plugin_id=plugin_id)
        elif capability in ("domain", "component", "port_type", "equation_provider", "solver"):
            parsed_api = parse_plugin_api(record.manifest.plugin_api)
            api_major = parsed_api[0] if parsed_api else 1
            if api_major < 2:
                raise ValidationError(f"能力 {capability} 需要 plugin_api 2.0")
            expected = {
                "domain": V2DomainSpec,
                "component": V2ComponentSpec,
                "port_type": V2PortTypeSpec,
                "equation_provider": V2EquationProviderSpec,
                "solver": V2SolverSpec,
            }[capability]
            if not isinstance(spec, expected):
                raise ValidationError(f"{capability} 注册项必须是 {expected.__name__}")
            registry = {
                "domain": self.domains,
                "component": self.components,
                "port_type": self.port_types,
                "equation_provider": self.equation_providers,
                "solver": self.solvers,
            }[capability]
            if kind in registry:
                raise ValidationError(f"{capability} 注册项已存在：{kind}")
            registry[kind] = spec
        elif capability == "data_io":
            if not isinstance(spec, DataFormatSpec):
                raise ValidationError("data_io 注册项必须是 DataFormatSpec")
            self.data_formats[kind] = spec
        elif capability == "panel":
            if not isinstance(spec, PanelSpec):
                raise ValidationError("panel 注册项必须是 PanelSpec")
            self.panels[kind] = spec
        elif capability == "template":
            if not isinstance(spec, TemplateSpec):
                raise ValidationError("template 注册项必须是 TemplateSpec")
            self.templates[kind] = spec
        elif capability == "visual":
            if not isinstance(spec, VisualSpec):
                raise ValidationError("visual 注册项必须是 VisualSpec")
            self.visuals[kind] = spec
        elif capability == "engine":
            if not isinstance(spec, EngineSpec):
                raise ValidationError("engine 注册项必须是 EngineSpec")
            if spec.mode in ("signal", "circuit", "vector"):
                raise ValidationError("插件不能替换内置引擎")
            # REM-B2-02 (PS-02)：注册键必须与 mode 完全一致（engine_registry 以 mode
            # 为键，create_engine/unload 均按 mode 查找，禁止套 _qualify 前缀）。
            spec_kind = getattr(spec, "kind", "") or ""
            if spec_kind and spec_kind != spec.mode:
                raise ValidationError(
                    f"engine 插件 kind({spec_kind!r}) 必须与 mode({spec.mode!r}) 一致"
                )
            kind = spec_kind or spec.mode
            self.engine_registry.register(spec, plugin_id=plugin_id)
        else:
            raise ValidationError(f"未实现的能力：{capability}")
        record.registered.setdefault(capability, []).append(kind)

    def _unload_record(self, record: PluginRecord) -> None:
        plugin_id = record.manifest.id
        self._release_security(record)
        for capability, kinds in list(record.registered.items()):
            for kind in kinds:
                if capability == "compute":
                    COMPUTE_SPECS.pop(kind, None)
                elif capability == "method":
                    METHOD_SPECS.pop(kind, None)
                elif capability == "element":
                    ELEMENT_SPECS.pop(kind, None)
                elif capability == "analysis":
                    unregister_analysis(kind)
                elif capability == "data_io":
                    self.data_formats.pop(kind, None)
                elif capability == "panel":
                    self.panels.pop(kind, None)
                elif capability == "template":
                    self.templates.pop(kind, None)
                elif capability == "visual":
                    self.visuals.pop(kind, None)
                elif capability == "engine":
                    self.engine_registry.unregister(kind)
                elif capability == "domain":
                    self.domains.pop(kind, None)
                elif capability == "component":
                    self.components.pop(kind, None)
                elif capability == "port_type":
                    self.port_types.pop(kind, None)
                elif capability == "equation_provider":
                    self.equation_providers.pop(kind, None)
                elif capability == "solver":
                    self.solvers.pop(kind, None)
        module = self._modules.pop(plugin_id, None)
        if module is not None:
            for name in [
                name
                for name in sys.modules
                if name.startswith("netlab_plugin_")
                and plugin_id.replace(".", "_") in name
            ]:
                sys.modules.pop(name, None)
        record.registered.clear()
        record.status = "disabled" if plugin_id in self._disabled else "discovered"

    def unload_all(self) -> None:
        with _PLUGIN_LOCK:
            for record in list(self._records.values()):
                if record.status == "loaded" or record.registered:
                    self._unload_record(record)

    def unload(self, plugin_id: str) -> dict[str, Any]:
        """卸载运行时注册但保留插件目录与启用状态。"""
        with _PLUGIN_LOCK:
            record = self._records.get(plugin_id)
            if record is None:
                raise KeyError(plugin_id)
            if plugin_id in REQUIRED_PLUGIN_IDS:
                raise ValidationError(f"插件 {plugin_id} 是必需插件，不能被卸载")
            if record.status == "loaded" or record.registered:
                self._unload_record(record)
            return record.summary()

    def forget(self, plugin_id: str) -> None:
        """移除记录（插件目录已被移走时使用），同时清理禁用状态。"""
        with _PLUGIN_LOCK:
            record = self._records.pop(plugin_id, None)
            if record is not None and (record.status == "loaded" or record.registered):
                self._unload_record(record)
            self._disabled.discard(plugin_id)
            self._save_state()

    def reload(self, plugin_id: str) -> dict[str, Any]:
        with _PLUGIN_LOCK:
            record = self._records.get(plugin_id)
            if record is None:
                raise KeyError(plugin_id)
            if record.status == "loaded":
                self._unload_record(record)
            self._load_record(record)
            return record.summary()

    def set_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        with _PLUGIN_LOCK:
            record = self._records.get(plugin_id)
            if record is None:
                raise KeyError(plugin_id)
            if not enabled and plugin_id in REQUIRED_PLUGIN_IDS:
                raise ValidationError(
                    f"插件 {plugin_id} 是必需插件（分析工作台依赖），不能被禁用"
                )
            if enabled:
                self._disabled.discard(plugin_id)
            else:
                self._disabled.add(plugin_id)
                if record.status == "loaded":
                    self._unload_record(record)
            self._save_state()
            if enabled:
                self._load_record(record)
            return record.summary()

    def required_issues(self) -> list[dict[str, Any]]:
        """必需插件缺失/未加载时返回具体原因，供启动门禁直接展示。"""
        issues: list[dict[str, Any]] = []
        for plugin_id in sorted(REQUIRED_PLUGIN_IDS):
            record = self._records.get(plugin_id)
            if record is None:
                issues.append(
                    {
                        "plugin_id": plugin_id,
                        "status": "missing",
                        "reason": f"未在 {self.root} 找到必需插件 {plugin_id}",
                    }
                )
                continue
            if record.status != "loaded":
                issues.append(
                    {
                        "plugin_id": plugin_id,
                        "status": record.status,
                        "reason": record.error
                        or f"必需插件 {plugin_id} 未加载（状态 {record.status}）",
                    }
                )
        return issues

    def summaries(self) -> list[dict[str, Any]]:
        return [record.summary() for record in self._records.values()]

    def records(self) -> dict[str, PluginRecord]:
        """公开只读快照：插件中心等应用服务不得直接访问 _records。"""
        return dict(self._records)

    def get_record(self, plugin_id: str) -> PluginRecord | None:
        return self._records.get(plugin_id)

    def load_record(self, plugin_id: str) -> None:
        """按插件 id 加载单个插件；供插件中心依赖顺序加载使用。"""
        record = self._records.get(plugin_id)
        if record is None:
            raise KeyError(plugin_id)
        self._load_record(record)

    def detail(self, plugin_id: str) -> dict[str, Any]:
        record = self._records.get(plugin_id)
        if record is None:
            raise KeyError(plugin_id)
        payload = record.summary()
        payload["data_formats"] = [
            key for key in self.data_formats if key.startswith(plugin_id + ".")
        ]
        payload["panels"] = [
            key
            for key in self.panels
            if key.startswith(plugin_id + ".") or key == plugin_id
        ]
        payload["visuals"] = [
            key for key in self.visuals if key.startswith(plugin_id + ".")
        ]
        payload["templates"] = [
            key for key in self.templates if key.startswith(plugin_id + ".")
        ]
        payload["domains"] = list(record.registered.get("domain", []))
        payload["components"] = list(record.registered.get("component", []))
        payload["port_types"] = list(record.registered.get("port_type", []))
        payload["equation_providers"] = list(
            record.registered.get("equation_provider", [])
        )
        payload["solvers"] = list(record.registered.get("solver", []))
        return payload


_MANAGER: PluginManager | None = None
_MANAGER_LOCK = threading.Lock()


def create_plugin_manager(
    *,
    root: str | Path | None = None,
    data_root: str | Path | None = None,
    host_version: str | None = None,
    engine_registry: EngineRegistry | None = None,
    permission_policy: PermissionPolicy | None = None,
) -> PluginManager:
    """创建独立的插件上下文；每个应用容器持有自己的实例。"""
    return PluginManager(
        root,
        data_root=data_root,
        host_version=host_version,
        engine_registry=engine_registry,
        permission_policy=permission_policy,
    )


_CURRENT_PLUGIN_MANAGER: contextvars.ContextVar[PluginManager | None] = (
    contextvars.ContextVar("netlab_plugin_manager", default=None)
)


def bind_plugin_manager(manager: PluginManager) -> contextvars.Token:
    """把应用容器的插件管理器绑定到当前请求/任务上下文。"""
    return _CURRENT_PLUGIN_MANAGER.set(manager)


def reset_plugin_manager(token: contextvars.Token) -> None:
    _CURRENT_PLUGIN_MANAGER.reset(token)


def get_plugin_manager(*, engine_registry: EngineRegistry | None = None) -> PluginManager:
    """兼容入口：按 EngineRegistry 返回作用域内 PluginManager。

    指定 registry 时在 registry 上挂载独立管理器，绝不修改既有管理器的
    engine_registry（A06）；未指定时优先返回当前应用上下文绑定的管理器，
    否则返回进程默认管理器供旧 CLI/测试使用。
    """
    current = _CURRENT_PLUGIN_MANAGER.get()
    if current is not None:
        return current
    global _MANAGER
    if engine_registry is not None:
        manager = getattr(engine_registry, "_plugin_manager", None)
        if manager is None:
            manager = PluginManager(engine_registry=engine_registry)
            setattr(engine_registry, "_plugin_manager", manager)
        return manager
    if _MANAGER is None:
        with _MANAGER_LOCK:
            if _MANAGER is None:
                _MANAGER = PluginManager()
    return _MANAGER


__all__ = [
    "PluginManager",
    "PluginManifest",
    "PluginRecord",
    "bind_plugin_manager",
    "create_plugin_manager",
    "get_plugin_manager",
    "reset_plugin_manager",
    "version_satisfies",
]
