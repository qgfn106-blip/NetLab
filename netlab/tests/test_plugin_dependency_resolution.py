"""A08：插件依赖解析测试（状态、版本、环、拓扑与坏插件隔离）。"""

from __future__ import annotations

from netlab.plugin_center.dependencies import DependencyResolver


def _item(plugin_id: str, *, version: str = "1.0.0", status: str = "discovered", dependencies=None):
    manifest = {"version": version}
    if dependencies:
        manifest["dependencies"] = dependencies
    return {
        "plugin_id": plugin_id,
        "status": status,
        "manifest": manifest,
    }


def test_dependency_order_places_dependency_first() -> None:
    result = DependencyResolver().resolve(
        [
            _item("com.example.child", dependencies={"com.example.base": ">=1.0"}),
            _item("com.example.base"),
        ]
    )
    assert result["order"].index("com.example.base") < result["order"].index("com.example.child")
    assert result["issues"] == []
    entry = result["dependencies"]["com.example.child"][0]
    assert entry["satisfied"] is True


def test_disabled_dependency_is_not_satisfied() -> None:
    result = DependencyResolver().resolve(
        [
            _item("com.example.base", status="disabled"),
            _item("com.example.child", dependencies={"com.example.base": ">=1.0"}),
        ]
    )
    entry = result["dependencies"]["com.example.child"][0]
    assert entry["satisfied"] is False
    assert any(issue["code"] == "dependency_disabled" for issue in result["issues"])


def test_failed_dependency_is_not_satisfied_and_isolated() -> None:
    result = DependencyResolver().resolve(
        [
            _item("com.example.base", status="error"),
            _item("com.example.child", dependencies={"com.example.base": ">=1.0"}),
            _item("com.example.good"),
        ]
    )
    entry = result["dependencies"]["com.example.child"][0]
    assert entry["satisfied"] is False
    assert any(issue["code"] == "dependency_load_failed" for issue in result["issues"])
    assert "com.example.good" in result["order"]
    assert not any(issue["plugin_id"] == "com.example.good" for issue in result["issues"])


def test_incompatible_dependency_is_not_satisfied() -> None:
    result = DependencyResolver().resolve(
        [
            _item("com.example.base", status="incompatible"),
            _item("com.example.child", dependencies={"com.example.base": ">=1.0"}),
        ]
    )
    assert result["dependencies"]["com.example.child"][0]["satisfied"] is False
    assert any(issue["code"] == "dependency_incompatible" for issue in result["issues"])


def test_invalid_version_range_is_reported_without_crash() -> None:
    result = DependencyResolver().resolve(
        [
            _item("com.example.base"),
            _item("com.example.child", dependencies={"com.example.base": "not-a-range"}),
        ]
    )
    assert any(issue["code"] == "invalid_version_range" for issue in result["issues"])
    assert result["dependencies"]["com.example.child"][0]["satisfied"] is False


def test_cycle_is_reported_and_topological_order_skips_cycle() -> None:
    result = DependencyResolver().resolve(
        [
            _item("com.example.a", dependencies={"com.example.b": ">=1.0"}),
            _item("com.example.b", dependencies={"com.example.a": ">=1.0"}),
        ]
    )
    assert result["cycles"] == ["com.example.a", "com.example.b"]
    assert any(issue["code"] == "cycle" for issue in result["issues"])
