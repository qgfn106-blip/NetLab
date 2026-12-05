#!/usr/bin/env python3
"""Check relative Markdown links and anchors across the repository docs."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

LINK_RE = re.compile(r"!?\[([^\]]*)\]\(([^)]+)\)")
SKIP_PREFIXES = ("http://", "https://", "mailto:", "tel:", "javascript:", "data:")
SKIP_DIRS = {".git", ".archify", "node_modules", "__pycache__", "build", "dist", "dist-sdist", ".venv", "venv", "NetlabExtras", "Private-Docs"}


def slugify(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace(chr(96), "")
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    text = re.sub(r"[\s_]+", "-", text, flags=re.UNICODE)
    return text.strip("-")


def headings(path: Path) -> set[str]:
    values: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^\s{0,3}(#{1,6})\s+(.*)$", line)
        if m:
            values.add(slugify(m.group(2)))
    return values


def iter_markdown(root: Path):
    for path in sorted(root.rglob("*.md")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        yield path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=Path(__file__).resolve().parents[1], type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    broken: list[dict[str, object]] = []
    checked = 0
    for md in iter_markdown(root):
        text = md.read_text(encoding="utf-8", errors="replace")
        for match in LINK_RE.finditer(text):
            raw = match.group(2).strip()
            if raw.startswith("<") and raw.endswith(">"):
                raw = raw[1:-1].strip()
            if not raw or raw.startswith(SKIP_PREFIXES):
                continue
            target, _, fragment = raw.partition("#")
            target = unquote(target.strip())
            fragment = unquote(fragment.strip())
            checked += 1
            if not target:
                dest = md
            else:
                dest = (md.parent / target).resolve()
            line = text.count("\n", 0, match.start()) + 1
            if not dest.exists():
                broken.append({"file": str(md.relative_to(root)), "line": line, "target": raw, "reason": "missing path"})
                continue
            if fragment and dest.is_file() and dest.suffix.lower() == ".md":
                if fragment not in headings(dest):
                    broken.append({"file": str(md.relative_to(root)), "line": line, "target": raw, "reason": "missing anchor"})
    result = {"passed": not broken, "checked": checked, "broken": broken}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"checked={checked} broken={len(broken)}")
        for item in broken:
            print(f"{item['file']}:{item['line']} -> {item['target']} ({item['reason']})")
    return 0 if not broken else 1


if __name__ == "__main__":
    sys.exit(main())
