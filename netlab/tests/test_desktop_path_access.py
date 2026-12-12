"""桌面路径授权与保存提示回归（R05）。"""

from __future__ import annotations

import pytest

from netlab.core.model.path_guard import allow_user_path, ensure_allowed_path
from netlab.core.common.limits import ValidationError
from netlab.desktop import path_trust
from netlab.desktop.webview_bridge import WebviewBridge


def test_user_selected_path_is_temporarily_allowed(tmp_path, monkeypatch):
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    target = outside / "project.netlab"
    monkeypatch.setenv("NETLAB_ALLOWED_ROOTS", str(root))
    with pytest.raises(ValidationError):
        ensure_allowed_path(target, purpose="打开工程")
    with allow_user_path(target):
        assert ensure_allowed_path(target, purpose="打开工程") == target
    with pytest.raises(ValidationError):
        ensure_allowed_path(target, purpose="打开工程")


def test_remember_path_survives_reload(tmp_path, monkeypatch):
    store = tmp_path / "trusted.json"
    monkeypatch.setattr(path_trust, "_trust_file", lambda: store)
    target = tmp_path / "d" / "project.netlab"
    assert path_trust.is_trusted_path(target) is False
    path_trust.remember_path(target)
    assert path_trust.is_trusted_path(target) is True
    assert path_trust.is_trusted_path(tmp_path / "other.netlab") is False


def test_webview_bridge_exposes_dirty_flag():
    bridge = object.__new__(WebviewBridge)
    bridge._dirty = False
    assert bridge.dirty is False
    bridge.set_dirty(True)
    assert bridge.dirty is True
