#!/usr/bin/env python3
"""FEM 冻结自动检查（G10）。

FEM 的数值算法、单元、积分、边界与求解器属于硬冻结范围。本脚本以 main
为基线，检查受冻结路径是否有任何 tracked/untracked 变更；有变更即失败。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN_PATHS = (
    "netlab/core/compute/fem.py",
    "netlab/server_fem",
    "netlab/tests/test_fem.py",
)


def _git(*args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def check(baseline: str) -> dict:
    diff = [line for line in _git("diff", "--name-only", baseline, "--", *FROZEN_PATHS).splitlines() if line.strip()]
    untracked = [
        line
        for line in _git("ls-files", "--others", "--exclude-standard", "--", *FROZEN_PATHS).splitlines()
        if line.strip()
    ]
    changed = sorted(set(diff) | set(untracked))
    return {
        "check": "G10-fem-freeze",
        "baseline": baseline,
        "frozen_paths": list(FROZEN_PATHS),
        "changed": changed,
        "passed": not changed,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", default="main")
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()
    result = check(args.baseline)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json_path:
        out = Path(args.json_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
