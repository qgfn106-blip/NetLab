"""应用内插件中心：扫描、依赖、权限、配置、诊断与生命周期服务。"""

from .configuration import ConfigurationManager, defaults_for, schema_from_manifest, validate_schema, validate_values
from .dependencies import DependencyResolver
from .diagnostics import DiagnosticService, PluginLogStore
from .manifest import ManifestValidation, validate_manifest
from .permissions import PERMISSION_CATALOG, PermissionManager
from .scanner import PluginScanner, ScannedPlugin
from .service import (
    PluginCenterService,
    bind_plugin_center,
    get_plugin_center,
    reset_plugin_center,
)

__all__ = [
    "ConfigurationManager",
    "DependencyResolver",
    "DiagnosticService",
    "ManifestValidation",
    "PERMISSION_CATALOG",
    "PermissionManager",
    "PluginCenterService",
    "PluginLogStore",
    "PluginScanner",
    "ScannedPlugin",
    "bind_plugin_center",
    "defaults_for",
    "get_plugin_center",
    "reset_plugin_center",
    "schema_from_manifest",
    "validate_manifest",
    "validate_schema",
    "validate_values",
]
