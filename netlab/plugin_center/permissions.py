"""插件中心权限展示适配。

权限目录与判定逻辑已下沉到 netlab.core.model.plugin_permissions；本模块只保留
插件中心使用的 PermissionManager 名称，避免 UI 层重复维护权限清单。
"""

from netlab.core.model.plugin_permissions import PERMISSION_CATALOG, PermissionPolicy


class PermissionManager(PermissionPolicy):
    """插件中心展示适配；真正的 manifest 权限闸门在 PluginManager 加载前执行。"""
