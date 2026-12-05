#!/usr/bin/env python3
"""NetLab 最小健康检查：包、PlotKit、前端资源、HTTP 应用、计算、插件、Runtime。"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _check(name: str, fn) -> dict:
    try:
        detail = fn()
        return {"name": name, "ok": True, "detail": detail}
    except Exception as exc:  # noqa: BLE001 - health report must contain the failure
        return {
            "name": name,
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(limit=3),
        }


def _python_package():
    import netlab
    return {"version": netlab.__version__, "path": str(Path(netlab.__file__).resolve().parent)}


def _plotkit():
    import plotkit
    return {"version": getattr(plotkit, "__version__", "unknown"), "path": str(Path(plotkit.__file__).resolve().parent)}


def _frontend():
    from netlab.server import FRONTEND_DIR
    index = Path(FRONTEND_DIR) / "index.html"
    if not index.is_file():
        raise FileNotFoundError(index)
    return {"frontend_dir": str(FRONTEND_DIR), "index_bytes": index.stat().st_size}


def _http_app():
    from netlab.server import app
    return {"routes": len(app.routes)}


def _compute():
    from netlab.core.model.templates import build_template
    from netlab.core.domain.model import Model
    model = Model.from_payload(build_template("rc_step"))
    compiled = model.compile()
    return {"compiled_fingerprint": compiled.fingerprint, "components": len(compiled.components)}


def _plugins():
    from netlab.plugins.manager import get_plugin_manager
    manager = get_plugin_manager()
    summaries = manager.scan(load=False)
    return {"count": len(summaries), "ids": sorted(item.get("id", "") for item in summaries)}


def _runtime():
    from netlab.core.model.templates import build_template
    from netlab.core.domain.model import Model
    model = Model.from_payload(build_template("rc_step"))
    runtime = model.compile().create_runtime()
    try:
        runtime.initialize()
        runtime.step(1.0e-5)
        return {"mode": model.mode, "generation": runtime.generation}
    finally:
        runtime.dispose()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()
    checks = [
        _check("python-package", _python_package),
        _check("plotkit", _plotkit),
        _check("frontend", _frontend),
        _check("http-app", _http_app),
        _check("compute", _compute),
        _check("plugin-scan", _plugins),
        _check("runtime", _runtime),
    ]
    payload = {"passed": all(item["ok"] for item in checks), "checks": checks}
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.json_path:
        out = Path(args.json_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
