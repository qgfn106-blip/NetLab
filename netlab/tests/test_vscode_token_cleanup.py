"""R04-23：VS Code Server 连接 token 文件必须在所有失败路径清理干净。"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from netlab import vscode_bridge as bridge


class _FakeProc:
    def __init__(self, returncode=None) -> None:
        self.returncode = returncode
        self.terminated = False
        self.waited = False
        self.killed = False

    def poll(self):
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout=None) -> int:
        self.waited = True
        return 0

    def kill(self) -> None:
        self.killed = True


@pytest.fixture(autouse=True)
def _reset_bridge(monkeypatch):
    bridge._cleanup_token_file()
    bridge._proc = None
    bridge._port = None
    bridge._error = None
    bridge._log_path = None
    yield
    proc = bridge._proc
    bridge._cleanup_token_file()
    bridge._proc = None
    bridge._port = None
    bridge._error = None
    bridge._log_path = None
    if proc is not None and proc.poll() is None:
        proc.terminate()


def _token_files() -> set[Path]:
    return set(Path(tempfile.gettempdir()).glob("netlab-vscode-token-*.txt"))


def _stub_server(monkeypatch, tmp_path, *, popen=None, serves=None, timeout=None):
    server = tmp_path / "server"
    (server / "out").mkdir(parents=True, exist_ok=True)
    (server / "out" / "server-main.js").write_text("// fake", encoding="utf-8")
    monkeypatch.setattr(bridge, "find_server_dir", lambda: server)
    monkeypatch.setattr(bridge, "_node_exec", lambda _dir: "node")
    monkeypatch.setattr(bridge, "_install_bundled_extensions", lambda *_a: None)
    monkeypatch.setattr(bridge, "_bindable", lambda _port: True)
    monkeypatch.setattr(bridge, "_default_folder", lambda: tmp_path)
    monkeypatch.setattr(bridge, "_serves", serves or (lambda _p, _t=None: True))
    if timeout is not None:
        monkeypatch.setattr(bridge, "_START_TIMEOUT", timeout)
    if popen is not None:
        monkeypatch.setattr(bridge.subprocess, "Popen", popen)
    return server


def test_write_token_file_cleans_partial_on_write_error(monkeypatch):
    before = _token_files()

    def boom(fd, data):
        raise OSError("disk full")

    monkeypatch.setattr(bridge.os, "write", boom)
    with pytest.raises(OSError):
        bridge._write_token_file("secret-token-value")
    assert _token_files() - before == set()
    assert bridge._token_file is None


def test_start_cleans_token_file_when_popen_fails(monkeypatch, tmp_path):
    before = _token_files()

    def fake_popen(*_a, **_k):
        raise OSError("cannot spawn node")

    _stub_server(monkeypatch, tmp_path, popen=fake_popen)
    info = bridge.start()
    assert info["running"] is False
    assert bridge._token_file is None
    assert _token_files() - before == set()


def test_start_cleans_token_file_when_server_exits(monkeypatch, tmp_path):
    before = _token_files()

    def fake_popen(*_a, **_k):
        return _FakeProc(returncode=1)

    _stub_server(monkeypatch, tmp_path, popen=fake_popen)
    info = bridge.start()
    assert info["running"] is False
    assert bridge._token_file is None
    assert _token_files() - before == set()


def test_start_cleans_token_file_on_timeout(monkeypatch, tmp_path):
    before = _token_files()
    proc = _FakeProc(returncode=None)

    def fake_popen(*_a, **_k):
        return proc

    # 超时设为 0：循环立即结束，进入启动超时失败分支
    _stub_server(monkeypatch, tmp_path, popen=fake_popen, timeout=0.0)
    info = bridge.start()
    assert info["running"] is False
    assert proc.terminated is True
    assert bridge._token_file is None
    assert bridge._proc is None
    assert _token_files() - before == set()


def test_start_cleans_token_file_when_install_fails(monkeypatch, tmp_path):
    before = _token_files()

    def boom(*_a, **_k):
        raise OSError("extension install boom")

    _stub_server(monkeypatch, tmp_path, popen=lambda *_a, **_k: _FakeProc())
    monkeypatch.setattr(bridge, "_install_bundled_extensions", boom)
    info = bridge.start()
    assert info["running"] is False
    assert bridge._token_file is None
    assert _token_files() - before == set()
