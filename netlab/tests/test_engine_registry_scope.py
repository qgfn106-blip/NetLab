from __future__ import annotations

import pytest

from netlab.core.model.engine_registry import (
    ENGINE_SPECS,
    engine_catalog,
    engine_registry_scope,
    register_engine,
)
from netlab.plugin_api.v1 import EngineSpec


def _spec(mode: str) -> EngineSpec:
    return EngineSpec(mode=mode, label=mode, description=mode, factory=lambda scene: object())


def test_engine_scope_isolates_registrations() -> None:
    before = set(ENGINE_SPECS)
    with engine_registry_scope():
        register_engine(_spec("scope-demo"))
        assert "scope-demo" in ENGINE_SPECS
        assert any(item["mode"] == "scope-demo" for item in engine_catalog())
    assert "scope-demo" not in ENGINE_SPECS
    assert set(ENGINE_SPECS) == before


def test_engine_scope_inherit_and_nested() -> None:
    with engine_registry_scope():
        register_engine(_spec("scope-outer"))
        with engine_registry_scope(inherit=True):
            assert "scope-outer" in ENGINE_SPECS
            register_engine(_spec("scope-inner"))
            assert "scope-inner" in ENGINE_SPECS
        assert "scope-inner" not in ENGINE_SPECS
        assert "scope-outer" in ENGINE_SPECS
    assert "scope-outer" not in ENGINE_SPECS


def test_engine_scope_restores_after_exception() -> None:
    before = dict(ENGINE_SPECS)
    with pytest.raises(RuntimeError):
        with engine_registry_scope():
            register_engine(_spec("scope-boom"))
            raise RuntimeError("boom")
    assert ENGINE_SPECS == before
