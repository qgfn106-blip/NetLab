"""严格语义化版本与版本范围解析（供插件系统复用）。

支持的版本：MAJOR.MINOR[.PATCH][-prerelease][+build]。
支持的范围：以空白或逗号分隔的比较子句，例如 '>=3.0 <4.0'、'>=3.0,<4.0'；
比较运算符为 >= > <= < == =。任何未消费的字符（如 '||'、'~='、通配符
或拼写错误）都会抛出 ValueError，避免旧版正则“抓到什么算什么”的宽松匹配。
"""

from __future__ import annotations

import re

SEMVER_RE = re.compile(
    r"^(\d+)\.(\d+)(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)
_CLAUSE_RE = re.compile(
    r"(>=|<=|>|<|==|=)?\s*v?(\d+\.\d+(?:\.\d+)?(?:[-+][0-9A-Za-z.-]+)?)"
)
_GAP_RE = re.compile(r"^[\s,]*$")


def _parse_full(value: str) -> tuple[int, int, int, tuple[str, ...]]:
    match = SEMVER_RE.match(str(value or "").strip())
    if not match:
        raise ValueError(f"非法语义化版本：{value!r}")
    major, minor, patch, prerelease = match.groups()
    parts = tuple(str(prerelease).split(".")) if prerelease else ()
    if any(not part for part in parts):
        raise ValueError(f"非法语义化预发布段：{value!r}")
    return int(major), int(minor), int(patch or 0), parts


def _compare_full(
    left: tuple[int, int, int, tuple[str, ...]],
    right: tuple[int, int, int, tuple[str, ...]],
) -> int:
    core_a, core_b = left[:3], right[:3]
    if core_a != core_b:
        return (core_a > core_b) - (core_a < core_b)
    pre_a, pre_b = left[3], right[3]
    if not pre_a and not pre_b:
        return 0
    if not pre_a:
        return 1
    if not pre_b:
        return -1
    for a, b in zip(pre_a, pre_b):
        if a == b:
            continue
        a_num, b_num = a.isdigit(), b.isdigit()
        if a_num and b_num:
            return (int(a) > int(b)) - (int(a) < int(b))
        if a_num != b_num:
            return -1 if a_num else 1
        return (a > b) - (a < b)
    return (len(pre_a) > len(pre_b)) - (len(pre_a) < len(pre_b))


def parse_semver(value: str) -> tuple[int, int, int]:
    major, minor, patch, _ = _parse_full(value)
    return major, minor, patch


def compare_versions(left: str, right: str) -> int:
    return _compare_full(_parse_full(left), _parse_full(right))


def parse_range(expression: str) -> tuple[tuple[str, tuple[int, int, int, tuple[str, ...]]], ...]:
    """把版本范围解析为不可变比较子句元组；非法表达式抛 ValueError。"""
    text = str(expression or "").strip()
    if not text:
        return ()
    matches = list(_CLAUSE_RE.finditer(text))
    if not matches:
        raise ValueError(f"非法版本范围：{expression!r}")
    cursor = 0
    clauses: list[tuple[str, tuple[int, int, int, tuple[str, ...]]]] = []
    for match in matches:
        gap = text[cursor : match.start()]
        if not _GAP_RE.fullmatch(gap):
            raise ValueError(f"非法版本范围：{expression!r}")
        raw_op, raw_version = match.groups()
        op = raw_op or "="
        if op == "==":
            op = "="
        clauses.append((op, _parse_full(raw_version)))
        cursor = match.end()
    if cursor != len(text):
        raise ValueError(f"非法版本范围：{expression!r}")
    return tuple(clauses)


def satisfies(version: str, expression: str) -> bool:
    current = _parse_full(version)
    for op, target in parse_range(expression):
        relation = _compare_full(current, target)
        if op == ">=" and relation < 0:
            return False
        if op == ">" and relation <= 0:
            return False
        if op == "<=" and relation > 0:
            return False
        if op == "<" and relation >= 0:
            return False
        if op == "=" and relation != 0:
            return False
    return True


def is_valid_range(expression: str) -> bool:
    try:
        parse_range(expression)
    except ValueError:
        return False
    return True


__all__ = [
    "SEMVER_RE",
    "compare_versions",
    "parse_semver",
    "is_valid_range",
    "parse_range",
    "satisfies",
]
