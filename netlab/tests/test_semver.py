"""严格语义化版本解析与版本范围匹配（N-09）。"""
from __future__ import annotations

import pytest

from netlab.core.semver import compare_versions, is_valid_range, parse_range, parse_semver, satisfies


def test_parse_semver_accepts_supported_grammar() -> None:
    assert parse_semver("1.2") == (1, 2, 0)
    assert parse_semver("1.2.3") == (1, 2, 3)
    assert parse_semver("1.2.3-beta.1+build.5") == (1, 2, 3)
    for bad in ("1", "1.2.3.4", "1.2.3-", "1.2.3+", "v1.2.3", "1.2.x"):
        with pytest.raises(ValueError):
            parse_semver(bad)


def test_compare_versions_orders_prerelease_correctly() -> None:
    assert compare_versions("1.0.0-alpha", "1.0.0") < 0
    assert compare_versions("1.0.0-alpha", "1.0.0-beta") < 0
    assert compare_versions("1.0.0-alpha.1", "1.0.0-alpha.2") < 0
    assert compare_versions("1.0.0-alpha.1", "1.0.0-alpha.beta") < 0
    assert compare_versions("1.0.0-beta", "1.0.0-beta.2") < 0
    assert compare_versions("1.0.0-rc.1", "1.0.0-rc.1") == 0


def test_range_is_strict_about_unknown_syntax() -> None:
    for bad in (">=3.0 || <2.0", "~=1.2", "1.2.*", ">=1.0junk", "=>1.0", ">= 3.0 <"):
        assert not is_valid_range(bad), bad
        with pytest.raises(ValueError):
            parse_range(bad)


def test_range_satisfies_comparisons_and_prerelease() -> None:
    assert satisfies("3.0.0", ">=3.0 <4.0")
    assert satisfies("3.9.9", ">=3.0, <4.0")
    assert not satisfies("4.0.0", ">=3.0 <4.0")
    assert satisfies("1.0.0", "=1.0")
    assert not satisfies("1.0.0-beta", ">=1.0.0")
    assert satisfies("2.0.0-beta", ">=2.0.0-beta <2.0.0")
