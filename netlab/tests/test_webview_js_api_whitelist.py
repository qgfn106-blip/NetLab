"""R04-12：pywebview js_api 只暴露白名单方法，并对入参做类型/长度/日志脱敏校验。"""

from __future__ import annotations

from netlab.desktop import webview_bridge as wb


def _public_methods(obj) -> set[str]:
    return {
        name
        for name in dir(obj)
        if not name.startswith("_") and callable(getattr(obj, name))
    }


def test_js_api_exposes_only_whitelisted_methods():
    api = wb.JsApi(wb.WebviewBridge())
    assert _public_methods(api) == set(wb._JS_API_WHITELIST)
    # 仅供应壳内部使用的能力不得对网页暴露
    for hidden in ("attach", "set_dirty", "command", "url"):
        assert hidden not in dir(api)


def test_bridge_js_api_returns_proxy():
    bridge = wb.WebviewBridge()
    api = bridge.js_api()
    assert isinstance(api, wb.JsApi)
    assert _public_methods(api) == set(wb._JS_API_WHITELIST)


def test_save_project_rejects_non_string_payload():
    api = wb.JsApi(wb.WebviewBridge())
    result = api.save_project(123)
    assert isinstance(result, str) and result.startswith("__error__")


def test_save_project_rejects_oversized_payload(monkeypatch):
    monkeypatch.setattr(wb, "_MAX_JS_STRING", 8)
    api = wb.JsApi(wb.WebviewBridge())
    result = api.save_project("x" * 64)
    assert isinstance(result, str) and result.startswith("__error__")


def test_oversized_error_does_not_echo_payload(monkeypatch):
    monkeypatch.setattr(wb, "_MAX_JS_STRING", 8)
    api = wb.JsApi(wb.WebviewBridge())
    secret = "SENSITIVE-PAYLOAD-SENSITIVE-PAYLOAD-0123456789"
    result = api.save_project(secret)
    assert result.startswith("__error__")
    assert secret not in result
    assert "SENSITIVE-PAYLOAD" not in result


def test_window_move_to_rejects_non_numeric():
    api = wb.JsApi(wb.WebviewBridge())
    assert api.window_move_to("bad", 1) is False


def test_window_resize_rejects_non_numeric():
    api = wb.JsApi(wb.WebviewBridge())
    assert api.window_resize(0, 0, "x", 1) is False


def test_valid_call_delegates_to_bridge(monkeypatch):
    bridge = wb.WebviewBridge()
    calls: dict[str, object] = {}

    def fake_save_project(payload, name=""):
        calls["save_project"] = (payload, name)
        return "/tmp/x.netlab"

    monkeypatch.setattr(bridge, "save_project", fake_save_project)
    api = wb.JsApi(bridge)
    assert api.save_project('{"a": 1}', None) == "/tmp/x.netlab"
    assert calls["save_project"] == ('{"a": 1}', "")


def test_redact_text_masks_connection_token_and_truncates():
    url = "http://127.0.0.1:8790/code/?tkn=abc123&x=1"
    redacted = wb._redact_text(url)
    assert "abc123" not in redacted
    assert "***" in redacted
    assert wb._redact_text("y" * 1000).endswith("…")


def test_js_error_prefix_and_redaction():
    msg = wb._js_error(RuntimeError("boom ?tkn=deadbeef"))
    assert msg.startswith("__error__")
    assert "deadbeef" not in msg
