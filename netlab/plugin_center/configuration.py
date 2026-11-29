"""插件配置：JSON Schema 子集校验与 data_root/<id>/config.json 持久化。

只支持插件中心实际需要的子集：object/properties/required/default/type/enum/
minimum/maximum/minLength/maxLength/pattern/items/additionalProperties。配置是
插件自己的数据，不写回安装目录。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ..core.common.limits import ValidationError

_SUPPORTED_TYPES = frozenset({"object", "array", "string", "number", "integer", "boolean", "null"})


def schema_from_manifest(raw: dict[str, Any]) -> dict[str, Any]:
    schema = raw.get("configuration")
    if schema is None:
        schema = raw.get("config_schema")
    if schema is None:
        return {"type": "object", "properties": {}}
    return schema


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (isinstance(value, (int, float)) and not isinstance(value, bool))
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def _validate_node(value: Any, schema: dict[str, Any], path: str, errors: list[str]) -> None:
    if not isinstance(schema, dict):
        errors.append(f"{path}: schema 必须是对象")
        return
    expected = schema.get("type")
    if expected is None and "properties" in schema:
        expected = "object"
    if expected is not None:
        if expected not in _SUPPORTED_TYPES:
            errors.append(f"{path}: 不支持的 schema 类型 {expected!r}")
            return
        if not _type_ok(value, expected):
            errors.append(f"{path}: 期望 {expected}，实际 {type(value).__name__}")
            return
    if expected == "object" or (expected is None and isinstance(value, dict)):
        properties = schema.get("properties") or {}
        if not isinstance(properties, dict):
            errors.append(f"{path}: properties 必须是对象")
            return
        required = schema.get("required") or []
        if not isinstance(required, list):
            errors.append(f"{path}: required 必须是数组")
            required = []
        for key in required:
            if key not in value:
                errors.append(f"{path}.{key}: 必填")
        for key, item in value.items():
            child = properties.get(key)
            if child is None:
                if schema.get("additionalProperties") is False:
                    errors.append(f"{path}.{key}: 不允许的额外字段")
                continue
            _validate_node(item, child, f"{path}.{key}", errors)
    elif expected == "array":
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                _validate_node(item, items, f"{path}[{index}]", errors)
    if isinstance(value, str):
        if "minLength" in schema and len(value) < int(schema["minLength"]):
            errors.append(f"{path}: 长度不能小于 {schema['minLength']}")
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            errors.append(f"{path}: 长度不能大于 {schema['maxLength']}")
        if "pattern" in schema:
            try:
                if re.search(str(schema["pattern"]), value) is None:
                    errors.append(f"{path}: 不匹配格式 {schema['pattern']}")
            except re.error:
                errors.append(f"{path}: schema pattern 非法")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: 不能小于 {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: 不能大于 {schema['maximum']}")
    enum = schema.get("enum")
    if isinstance(enum, list) and value not in enum:
        errors.append(f"{path}: 必须是 {enum!r} 之一")


def validate_schema(schema: Any) -> dict[str, Any]:
    if not isinstance(schema, dict):
        raise ValidationError("configuration 必须是 JSON Schema 对象")
    if schema.get("type") not in (None, "object"):
        raise ValidationError("configuration.type 必须是 object")
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        raise ValidationError("configuration.properties 必须是对象")
    for key, child in properties.items():
        if not isinstance(child, dict):
            raise ValidationError(f"configuration.properties.{key} 必须是对象")
        expected = child.get("type")
        if expected is not None and expected not in _SUPPORTED_TYPES:
            raise ValidationError(f"configuration.properties.{key}.type 不支持：{expected}")
    required = schema.get("required", [])
    if not isinstance(required, list) or any(not isinstance(item, str) for item in required):
        raise ValidationError("configuration.required 必须是字符串数组")
    unknown = [key for key in required if key not in properties]
    if unknown:
        raise ValidationError(f"configuration.required 引用了未定义字段：{', '.join(unknown)}")
    return schema


def defaults_for(schema: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, child in (schema.get("properties") or {}).items():
        if isinstance(child, dict) and "default" in child:
            result[key] = child["default"]
        elif isinstance(child, dict) and (child.get("type") == "object" or "properties" in child):
            nested = defaults_for(child)
            if nested:
                result[key] = nested
    return result


def validate_values(schema: dict[str, Any], values: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(values, dict):
        return ["配置必须是 JSON 对象"]
    _validate_node(values, schema, "config", errors)
    return errors


class ConfigurationManager:
    def __init__(self, data_root: str | Path) -> None:
        self.data_root = Path(data_root)

    def path_for(self, plugin_id: str) -> Path:
        return self.data_root / plugin_id / "config.json"

    def load(self, plugin_id: str, raw_manifest: dict[str, Any]) -> dict[str, Any]:
        schema = schema_from_manifest(raw_manifest)
        defaults = defaults_for(schema)
        values = dict(defaults)
        errors: list[str] = []
        path = self.path_for(plugin_id)
        if path.is_file():
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(stored, dict):
                    values.update(stored)
                else:
                    errors.append("配置文件必须是 JSON 对象")
            except (OSError, ValueError) as exc:
                errors.append(f"读取配置失败：{exc}")
        errors.extend(validate_values(schema, values))
        return {
            "schema": schema,
            "values": values,
            "defaults": defaults,
            "errors": errors,
            "path": str(path),
        }

    def save(self, plugin_id: str, schema: dict[str, Any], values: Any) -> dict[str, Any]:
        validate_schema(schema)
        errors = validate_values(schema, values)
        if errors:
            raise ValidationError("配置校验失败：" + "；".join(errors))
        path = self.path_for(plugin_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(values, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return {"values": values, "path": str(path), "errors": []}

    def ensure(self, plugin_id: str, raw_manifest: dict[str, Any]) -> dict[str, Any]:
        """首次加载时把 schema 默认值落盘，后续用户配置不被覆盖。"""
        schema = schema_from_manifest(raw_manifest)
        path = self.path_for(plugin_id)
        if not path.exists():
            defaults = defaults_for(schema)
            if defaults:
                self.save(plugin_id, schema, defaults)
        return self.load(plugin_id, raw_manifest)
