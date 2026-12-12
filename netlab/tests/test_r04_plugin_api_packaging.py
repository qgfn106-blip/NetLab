"""R04-19 回归：Plugin API 版本单一来源、manifest 校验一致、wheel/schema 路径一致。"""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

import netlab.plugin_api as plugin_api
from netlab import contracts
from netlab.plugin_api import _version
from netlab.plugin_api import v1, v2
from netlab.plugin_center import manifest as center_manifest
from netlab.plugins.manager import PluginManifest

ROOT = Path(__file__).resolve().parents[2]


def _payload(plugin_api_version: str) -> dict:
    return {
        "schema": "netlab-plugin/1",
        "id": "com.example.version",
        "name": "Version",
        "version": "1.0.0",
        "plugin_api": plugin_api_version,
        "netlab": ">=3.0 <4.0",
        "entry": "plugin:register",
        "capabilities": ["compute"],
        "permissions": ["recorder"],
        "trust": "unverified",
    }


def test_version_has_single_source() -> None:
    assert v1.PLUGIN_API_VERSION == _version.PLUGIN_API_VERSION_V1 == "1.0"
    assert v2.PLUGIN_API_VERSION == _version.PLUGIN_API_VERSION_V2 == "2.0"
    assert (
        plugin_api.LATEST_PLUGIN_API_VERSION
        == _version.LATEST_PLUGIN_API_VERSION
        == "2.0"
    )
    assert plugin_api.PLUGIN_SCHEMA == v1.PLUGIN_SCHEMA == "netlab-plugin/1"
    assert plugin_api.SUPPORTED_PLUGIN_API_MAJORS == (1, 2)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("1.0", True),
        ("2.0", True),
        ("3.0", False),
        ("0.9", False),
        ("1", False),
        ("", False),
    ],
)
def test_manifest_and_center_agree_on_plugin_api(value: str, expected: bool) -> None:
    assert _version.is_supported_plugin_api(value) is expected
    payload = _payload(value)
    if expected:
        assert PluginManifest.from_payload(payload).plugin_api == value
        assert center_manifest.validate_manifest(payload).manifest.plugin_api == value
    else:
        with pytest.raises(Exception):
            PluginManifest.from_payload(payload)
        with pytest.raises(Exception):
            center_manifest.validate_manifest(payload)


def test_center_compatibility_policy_matches_versions() -> None:
    from netlab.plugin_center.service import plugin_api_compatibility

    assert plugin_api_compatibility("2.0")["status"] == "current"
    assert plugin_api_compatibility("1.0")["status"] == "deprecated"
    assert plugin_api_compatibility("3.0")["status"] == "unsupported"


def test_schema_dir_prefers_packaged_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package_dir = tmp_path / "netlab" / "contracts"
    schemas = package_dir / "schemas"
    schemas.mkdir(parents=True)
    (schemas / "frame.schema.json").write_text("{}", encoding="utf-8")
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.delenv("NETLAB_CANONICAL_DIR", raising=False)
    monkeypatch.setattr(contracts, "__file__", str(package_dir / "__init__.py"))
    assert contracts.schema_dir() == schemas


def test_schema_source_tree_path_contains_all_contracts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NETLAB_CANONICAL_DIR", raising=False)
    directory = contracts.schema_dir()
    for name in ("channel_key", "frame", "project", "plot_spec"):
        assert (directory / f"{name}.schema.json").is_file(), directory


def test_built_wheel_contains_contract_schemas_and_version_module(
    tmp_path: Path,
) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            ".",
            "--no-deps",
            "--wheel-dir",
            str(tmp_path),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    wheels = list(tmp_path.glob("*.whl"))
    assert len(wheels) == 1, wheels
    names = zipfile.ZipFile(wheels[0]).namelist()
    assert any(name.endswith("netlab/plugin_api/_version.py") for name in names)
    for name in ("channel_key", "frame", "project", "plot_spec"):
        assert any(
            entry.endswith(f"netlab/contracts/schemas/{name}.schema.json")
            for entry in names
        ), name
