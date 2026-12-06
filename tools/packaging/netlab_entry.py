"""PyInstaller entry for the netlab desktop app.

Frozen: bundle resources live under sys._MEIPASS. We point NETLAB_FRONTEND_DIR
there before importing netlab (whose server resolves FRONTEND_DIR at import time).
"""

import os
import sys
from pathlib import Path


def _resource_base() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


_base = _resource_base()
_frontend = os.path.join(_base, "frontend")
if not os.path.isdir(_frontend):
    _frontend = os.path.join(_base, "netlab", "static")
if os.path.isdir(_frontend):
    os.environ.setdefault("NETLAB_FRONTEND_DIR", _frontend)

if getattr(sys, "frozen", False):
    # Plugin state must live in the user profile: Program Files (all-users
    # installs) is read-only for a non-admin process.
    os.environ.setdefault(
        "NETLAB_PLUGIN_DATA_DIR", str(Path.home() / ".netlab" / "plugin_data")
    )

from netlab.desktop.webview_app import main  # noqa: E402

raise SystemExit(main())
