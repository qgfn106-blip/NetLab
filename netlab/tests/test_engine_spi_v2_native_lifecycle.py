"""Engine SPI v2 原生生命周期契约测试。"""

from __future__ import annotations

import pytest

from netlab.core.common.limits import ValidationError
from netlab.core.model.engine_registry import (
    assemble_engine,
    register_engine,
    unregister_engine,
)
from netlab.core.model.plugins import PluginManifest
from netlab.core.model.scene import Scene
from netlab.plugin_api.v1 import EngineSpec
from netlab.plugin_api.v2 import (
    PLUGIN_API_VERSION,
    PluginRuntime,
    is_native_lifecycle_spec,
    missing_native_lifecycle_methods,
    version_major,
)

NATIVE_MODE = "spi2_native_mode"
LEGACY_MODE = "spi2_legacy_mode"


class _Compiled:
    mode = NATIVE_MODE


class _Runtime:
    def __init__(self, engine, scene, initial_state=None):
        self.engine = engine
        self.scene = scene
        self.initial_state = initial_state
        self.steps = 0

    def step(self, dt, *, deadline=None):
        self.steps += 1
        return dt

    def stats(self):
        return {"steps": self.steps}

    def reset(self):
        self.steps = 0

    def zero_time(self):
        return None

    def probes(self):
        return {"steps": self.steps}

    def snapshot(self):
        return {"steps": self.steps}

    def restore(self, snapshot):
        self.steps = int(snapshot["steps"])

    def dispose(self):
        return None


class _NativeEngine:
    def __init__(self, scene=None):
        self.scene = scene

    def compile(self):
        return _Compiled()

    def create_runtime(self, compiled, *, initial_state=None, block_instances=None, solver_options=None):
        assert isinstance(compiled, _Compiled)
        return _Runtime(self, self.scene, initial_state=initial_state)


class _LegacyEngine:
    def build(self, scene, store):
        return None

    def step(self, dt):
        return None

    def reset(self):
        return None

    def probes(self):
        return {}

    def stats(self):
        return {}


def _spec(mode, factory, version=""):
    return EngineSpec(
        mode=mode,
        label=mode,
        description=mode,
        factory=factory,
        node_kinds=("manual",),
        edge_kinds=("scale",),
        version=version,
    )


def test_version_probe_helpers():
    assert PLUGIN_API_VERSION.startswith("2.")
    assert version_major("2.0.1") == 2
    assert version_major("1.9") == 1
    assert version_major("") is None
    assert is_native_lifecycle_spec(_spec(NATIVE_MODE, _NativeEngine, "2.0"))
    assert not is_native_lifecycle_spec(_spec(LEGACY_MODE, _LegacyEngine))
    assert missing_native_lifecycle_methods(_NativeEngine()) == ()
    class_has_compile = type("OnlyCompile", (), {"compile": lambda self: None})()
    assert missing_native_lifecycle_methods(class_has_compile) == ("create_runtime",)


def test_v1_spec_still_uses_compat_adapter():
    register_engine(_spec(LEGACY_MODE, lambda scene: _LegacyEngine()))
    try:
        scene = Scene(mode=LEGACY_MODE)
        assembly = assemble_engine(LEGACY_MODE, scene)
        assert type(assembly.runtime).__name__ == "_PluginRuntime"
        assert isinstance(assembly.model, _LegacyEngine)
    finally:
        unregister_engine(LEGACY_MODE)


def test_v2_native_spec_avoids_compat_adapter():
    register_engine(_spec(NATIVE_MODE, lambda scene: _NativeEngine(scene), "2.0"))
    try:
        scene = Scene(mode=NATIVE_MODE)
        engine = scene.ensure_engine()
        assert isinstance(engine, _NativeEngine)
        assert scene._assembly is not None
        assert type(scene._assembly.runtime).__name__ == "_Runtime"
        assert type(scene._assembly.compiled).__name__ == "_Compiled"
        assert scene._assembly.runtime.engine is engine
    finally:
        unregister_engine(NATIVE_MODE)


def test_v2_registration_rejects_missing_methods():
    class _OnlyCompile:
        def __init__(self, scene=None):
            pass

        def compile(self):
            return _Compiled()

    with pytest.raises(ValidationError, match="create_runtime"):
        register_engine(_spec("spi2_missing_mode", _OnlyCompile, "2.0"))


def test_v2_registration_never_instantiates_factory():
    calls = []

    def factory(scene):
        calls.append(scene)
        return _NativeEngine(scene)

    factory.model_type = _NativeEngine
    register_engine(_spec("spi2_lazy_mode", factory, "2.0"))
    try:
        assert calls == []
    finally:
        unregister_engine("spi2_lazy_mode")


def test_v2_assembly_rejects_none_factory():
    register_engine(_spec("spi2_none_mode", lambda scene: None, "2.0"))
    try:
        with pytest.raises(RuntimeError, match="引擎工厂没有返回实例"):
            assemble_engine("spi2_none_mode", Scene(mode="spi2_none_mode"))
    finally:
        unregister_engine("spi2_none_mode")


def test_v2_compile_must_return_independent_object():
    class _SelfCompiling(_NativeEngine):
        def compile(self):
            return self

    register_engine(_spec("spi2_self_mode", lambda scene: _SelfCompiling(scene), "2.0"))
    try:
        with pytest.raises(RuntimeError, match="独立编译产物"):
            assemble_engine("spi2_self_mode", Scene(mode="spi2_self_mode"))
    finally:
        unregister_engine("spi2_self_mode")


def test_v2_native_runtime_supports_scene_step_surface():
    register_engine(_spec(NATIVE_MODE, lambda scene: _NativeEngine(scene), "2.0"))
    try:
        scene = Scene(mode=NATIVE_MODE)
        scene.ensure_engine()
        runtime = scene.assembly.runtime
        assert isinstance(runtime, PluginRuntime)
        stats = scene.step(0.1)
        assert stats["steps"] == 1
        scene.zero_time()
        scene.reset()
        assert runtime.steps == 0
    finally:
        unregister_engine(NATIVE_MODE)


def test_manifest_accepts_api_major_two():
    payload = {
        "schema": "netlab-plugin/1",
        "id": "com.example.native",
        "name": "Native",
        "version": "1.0.0",
        "plugin_api": "2.0",
        "netlab": ">=3.0.0",
        "entry": "pkg:register",
        "capabilities": ["engine"],
    }
    manifest = PluginManifest.from_payload(payload)
    assert manifest.plugin_api == "2.0"

    payload["plugin_api"] = "3.0"
    with pytest.raises(ValidationError, match="1 或 2"):
        PluginManifest.from_payload(payload)
