"""HTTP 中间件：只做协议层关注点，不承载业务规则。"""
from __future__ import annotations


def request_id_from(headers: dict[str, str]) -> str:
    return str(headers.get("x-request-id") or "")
