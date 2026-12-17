"""Equation IR v2 表达式 AST 与前向自动微分（Forward-mode AD）。

节点不可变、可序列化、可指纹化。求值期一次前向传播同时得到节点值与
对全部出现变量（``x:``）、导数变量（``d:``）与输入（``u:``）的局部偏导，
支持按残差行做稀疏 Jacobian 装配。本模块不依赖 compute/runtime。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Callable, Mapping

from ...domain.instances import stable_fingerprint

Gradient = dict[str, float]


def _merge(
    target: Gradient,
    source: Mapping[str, float],
    scale: float,
) -> None:
    if scale == 0.0:
        return
    for key, value in source.items():
        target[key] = target.get(key, 0.0) + scale * value


def _const_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"表达式常量不是数值：{value!r}") from exc


class Expr:
    """表达式节点基类。"""

    def forward(self, env: "EvalEnvironment") -> tuple[float, Gradient]:  # pragma: no cover
        raise NotImplementedError

    def dependencies(self) -> frozenset[str]:
        return frozenset()

    def to_dict(self) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def fingerprint(self) -> str:
        return stable_fingerprint(self.to_dict())


@dataclass(frozen=True)
class EvalEnvironment:
    """表达式求值环境。"""

    variables: Mapping[str, float] = field(default_factory=dict)
    dots: Mapping[str, float] = field(default_factory=dict)
    params: Mapping[str, float] = field(default_factory=dict)
    time: float = 0.0
    inputs: Mapping[str, float] = field(default_factory=dict)
    waveform: Callable[[Mapping[str, Any], float], float] | None = None
    source_scale: float = 1.0


@dataclass(frozen=True)
class Const(Expr):
    value: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _const_float(self.value))

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        return self.value, {}

    def to_dict(self) -> dict[str, Any]:
        return {"node": "const", "value": self.value}


@dataclass(frozen=True)
class VarRef(Expr):
    name: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", str(self.name))

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        return float(env.variables.get(self.name, 0.0)), {f"x:{self.name}": 1.0}

    def dependencies(self) -> frozenset[str]:
        return frozenset((f"x:{self.name}",))

    def to_dict(self) -> dict[str, Any]:
        return {"node": "var", "name": self.name}


@dataclass(frozen=True)
class DotVarRef(Expr):
    name: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", str(self.name))

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        return float(env.dots.get(self.name, 0.0)), {f"d:{self.name}": 1.0}

    def dependencies(self) -> frozenset[str]:
        return frozenset((f"d:{self.name}",))

    def to_dict(self) -> dict[str, Any]:
        return {"node": "dot", "name": self.name}


@dataclass(frozen=True)
class ParamRef(Expr):
    name: str
    default: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", str(self.name))
        object.__setattr__(self, "default", _const_float(self.default))

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        return float(env.params.get(self.name, self.default)), {}

    def to_dict(self) -> dict[str, Any]:
        return {"node": "param", "name": self.name, "default": self.default}


@dataclass(frozen=True)
class TimeRef(Expr):
    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        return float(env.time), {}

    def to_dict(self) -> dict[str, Any]:
        return {"node": "time"}


@dataclass(frozen=True)
class InputRef(Expr):
    """小信号/独立激励输入变量（AC 求 F_u 的列）。"""

    name: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", str(self.name))

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        return float(env.inputs.get(self.name, 0.0)), {f"u:{self.name}": 1.0}

    def dependencies(self) -> frozenset[str]:
        return frozenset((f"u:{self.name}",))

    def to_dict(self) -> dict[str, Any]:
        return {"node": "input", "name": self.name}


@dataclass(frozen=True)
class WaveformRef(Expr):
    """时间波形激励；spec 为规范化 (key, primitive) 元组。"""

    spec: tuple[tuple[str, Any], ...]

    def __post_init__(self) -> None:
        normalized = tuple(
            (str(key), value if isinstance(value, str) else _const_float(value))
            for key, value in dict(self.spec).items()
        )
        object.__setattr__(self, "spec", normalized)

    def _spec_dict(self) -> dict[str, Any]:
        return dict(self.spec)

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        if env.waveform is None:
            raise ValueError("波形表达式求值需要提供环境波形函数")
        value = float(env.waveform(self._spec_dict(), env.time)) * float(env.source_scale)
        return value, {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "waveform",
            "spec": [[key, value] for key, value in self.spec],
        }


@dataclass(frozen=True)
class Unary(Expr):
    op: str
    arg: Expr

    def __post_init__(self) -> None:
        object.__setattr__(self, "op", str(self.op).lower())

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        x, dx = self.arg.forward(env)
        op = self.op
        if op == "neg":
            return -x, {k: -v for k, v in dx.items()}
        if op == "exp":
            value = _safe_exp(x)
            return value, {k: value * v for k, v in dx.items()}
        if op == "log":
            if x <= 0.0:
                raise ValueError(f"log 参数必须大于 0，得到 {x!r}")
            return _math_log(x), {k: v / x for k, v in dx.items()}
        if op == "sin":
            return _math_sin(x), {k: _math_cos(x) * v for k, v in dx.items()}
        if op == "cos":
            return _math_cos(x), {k: -_math_sin(x) * v for k, v in dx.items()}
        if op == "tanh":
            value = _math_tanh(x)
            scale = 1.0 - value * value
            return value, {k: scale * v for k, v in dx.items()}
        if op == "sqrt":
            if x < 0.0:
                raise ValueError(f"sqrt 参数必须非负，得到 {x!r}")
            value = _math_sqrt(x)
            scale = 0.5 / value if value > 0.0 else 0.0
            return value, {k: scale * v for k, v in dx.items()}
        if op == "abs":
            return abs(x), {k: (1.0 if x >= 0.0 else -1.0) * v for k, v in dx.items()}
        raise ValueError(f"未知一元运算：{op!r}")

    def dependencies(self) -> frozenset[str]:
        return self.arg.dependencies()

    def to_dict(self) -> dict[str, Any]:
        return {"node": "unary", "op": self.op, "arg": self.arg.to_dict()}


@dataclass(frozen=True)
class Binary(Expr):
    op: str
    left: Expr
    right: Expr

    def __post_init__(self) -> None:
        object.__setattr__(self, "op", str(self.op).lower())

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        a, da = self.left.forward(env)
        b, db = self.right.forward(env)
        op = self.op
        if op == "add":
            grad: Gradient = {}
            _merge(grad, da, 1.0)
            _merge(grad, db, 1.0)
            return a + b, grad
        if op == "sub":
            grad = {}
            _merge(grad, da, 1.0)
            _merge(grad, db, -1.0)
            return a - b, grad
        if op == "mul":
            grad = {}
            _merge(grad, da, b)
            _merge(grad, db, a)
            return a * b, grad
        if op == "div":
            if b == 0.0:
                raise ValueError("表达式除法分母为零")
            grad = {}
            _merge(grad, da, 1.0 / b)
            _merge(grad, db, -a / (b * b))
            return a / b, grad
        if op == "pow":
            if a < 0.0 and not float(b).is_integer():
                raise ValueError(f"负数非整数次幂：{a!r}^{b!r}")
            value = a ** b
            grad = {}
            if a != 0.0:
                _merge(grad, da, b * (a ** (b - 1.0)) if b != 0.0 else 0.0)
            elif b == 1.0:
                _merge(grad, da, 1.0)
            if a > 0.0:
                _merge(grad, db, value * _math_log(a))
            return value, grad
        raise ValueError(f"未知二元运算：{op!r}")

    def dependencies(self) -> frozenset[str]:
        return self.left.dependencies() | self.right.dependencies()

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "binary",
            "op": self.op,
            "left": self.left.to_dict(),
            "right": self.right.to_dict(),
        }


@dataclass(frozen=True)
class Compare(Expr):
    op: str
    left: Expr
    right: Expr

    def __post_init__(self) -> None:
        object.__setattr__(self, "op", str(self.op).lower())

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        a, _ = self.left.forward(env)
        b, _ = self.right.forward(env)
        if self.op == "lt":
            flag = a < b
        elif self.op == "le":
            flag = a <= b
        elif self.op == "gt":
            flag = a > b
        elif self.op == "ge":
            flag = a >= b
        elif self.op == "eq":
            flag = a == b
        else:
            raise ValueError(f"未知比较运算：{self.op!r}")
        return (1.0 if flag else 0.0), {}

    def dependencies(self) -> frozenset[str]:
        return self.left.dependencies() | self.right.dependencies()

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "compare",
            "op": self.op,
            "left": self.left.to_dict(),
            "right": self.right.to_dict(),
        }


@dataclass(frozen=True)
class Piecewise(Expr):
    branches: tuple[tuple[Expr, Expr], ...]
    otherwise: Expr

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "branches",
            tuple((condition, value) for condition, value in self.branches),
        )

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        for condition, value in self.branches:
            flag, _ = condition.forward(env)
            if flag:
                return value.forward(env)
        return self.otherwise.forward(env)

    def dependencies(self) -> frozenset[str]:
        keys: set[str] = set(self.otherwise.dependencies())
        for condition, value in self.branches:
            keys |= condition.dependencies()
            keys |= value.dependencies()
        return frozenset(keys)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "piecewise",
            "branches": [
                [condition.to_dict(), value.to_dict()]
                for condition, value in self.branches
            ],
            "otherwise": self.otherwise.to_dict(),
        }


def _safe_exp(x: float) -> float:
    import math

    return math.exp(min(x, 60.0))


def _math_log(x: float) -> float:
    import math

    return math.log(x)


def _math_sin(x: float) -> float:
    import math

    return math.sin(x)


def _math_cos(x: float) -> float:
    import math

    return math.cos(x)


def _math_tanh(x: float) -> float:
    import math

    return math.tanh(x)


def _math_sqrt(x: float) -> float:
    import math

    return math.sqrt(x)


# ---- 白名单函数 -------------------------------------------------------------


def _fn_clamp(values: tuple[float, ...]) -> tuple[float, tuple[float, ...]]:
    x, lo, hi = values
    if x < lo:
        return lo, (0.0, 1.0, 0.0)
    if x > hi:
        return hi, (0.0, 0.0, 1.0)
    return x, (1.0, 0.0, 0.0)


def _fn_exp60(values: tuple[float, ...]) -> tuple[float, tuple[float, ...]]:
    """指数钳位在 60（与 Diode._conductance 一致：导纳用 clamp 后的指数）。"""
    import math

    x = min(values[0], 60.0)
    e = math.exp(x)
    return e - 1.0, (e,)


def _fn_softplus40(values: tuple[float, ...]) -> tuple[float, tuple[float, ...]]:
    """Zener 反向击穿平滑 softplus（x 上限 40，导数取 sigmoid(clamp(x,40))）。"""
    import math

    raw = values[0]
    x = min(raw, 40.0)
    if x >= 40.0:
        value = 0.1 * x
    else:
        value = 0.1 * math.log1p(math.exp(x))
    deriv = 0.1 / (1.0 + math.exp(-max(-60.0, min(60.0, x))))
    return value, (deriv,)


def _fn_sigmoid(values: tuple[float, ...]) -> tuple[float, tuple[float, ...]]:
    import math

    x = max(-60.0, min(60.0, values[0]))
    s = 1.0 / (1.0 + math.exp(-x))
    return s, (s * (1.0 - s),)


def _fn_opamp_span(values: tuple[float, ...]) -> tuple[float, tuple[float, ...]]:
    """旧边同相/反相运放：value = span * tanh(clamp(gain*u/span, ±20))。"""
    import math

    u, gain, span = values
    span = max(abs(span), 1.0e-6)
    raw = gain * u / span
    ratio = max(-20.0, min(20.0, raw))
    sat = math.tanh(ratio)
    value = span * sat
    in_range = abs(raw) <= 20.0
    slope = max(gain * (1.0 - sat * sat), 1.0e-9) if in_range else 1.0e-9
    d_span = sat if in_range else (1.0 if raw > 0.0 else -1.0)
    return value, (slope, 0.0, d_span)


def _fn_opamp_rails(values: tuple[float, ...]) -> tuple[float, tuple[float, ...]]:
    """器件节点轨到轨运放：out_rel = span*(1+tanh(clamp(gain*u/span,±20)))/2。"""
    import math

    u, vplus, vminus, gain = values
    raw_span = vplus - vminus
    clamped_span = raw_span < 1.0e-6
    span = max(raw_span, 1.0e-6)
    raw = gain * u / span
    ratio = max(-20.0, min(20.0, raw))
    sat = math.tanh(ratio)
    value = span * (1.0 + sat) / 2.0
    in_range = abs(raw) <= 20.0
    slope = max(gain * (1.0 - sat * sat) / 2.0, 1.0e-12) if in_range else 1.0e-12
    d_span = (1.0 + sat) / 2.0 if not clamped_span else 0.0
    return value, (slope, d_span, -d_span, 0.0)


def _fn_opamp_level(values: tuple[float, ...]) -> tuple[float, tuple[float, ...]]:
    """器件节点固定电源轨运放：out_rel = base + span*(1+sat)/2。"""
    import math

    u, gain, span, base = values
    span = max(abs(span), 1.0e-6)
    raw = gain * u / span
    ratio = max(-20.0, min(20.0, raw))
    sat = math.tanh(ratio)
    value = base + span * (1.0 + sat) / 2.0
    in_range = abs(raw) <= 20.0
    slope = max(gain * (1.0 - sat * sat) / 2.0, 1.0e-12) if in_range else 1.0e-12
    return value, (slope, 0.0, 0.0, 0.0)


def _fn_slew_clamp(values: tuple[float, ...]) -> tuple[float, tuple[float, ...]]:
    value, previous, limit = values
    limit = max(0.0, limit)
    if value > previous + limit:
        return previous + limit, (0.0, 1.0, 1.0)
    if value < previous - limit:
        return previous - limit, (0.0, 1.0, -1.0)
    return value, (1.0, 0.0, 0.0)


FUNCTIONS: Mapping[str, Callable[[tuple[float, ...]], tuple[float, tuple[float, ...]]]] = (
    MappingProxyType(
        {
            "clamp": _fn_clamp,
            "exp60": _fn_exp60,
            "softplus40": _fn_softplus40,
            "sigmoid": _fn_sigmoid,
            "opamp_span": _fn_opamp_span,
            "opamp_rails": _fn_opamp_rails,
            "opamp_level": _fn_opamp_level,
            "slew_clamp": _fn_slew_clamp,
        }
    )
)

_FUNCTION_ARITY: Mapping[str, int] = MappingProxyType(
    {
        "clamp": 3,
        "exp60": 1,
        "softplus40": 1,
        "sigmoid": 1,
        "opamp_span": 3,
        "opamp_rails": 4,
        "opamp_level": 4,
        "slew_clamp": 3,
    }
)


@dataclass(frozen=True)
class FunctionCall(Expr):
    name: str
    args: tuple[Expr, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", str(self.name))
        object.__setattr__(self, "args", tuple(self.args))
        if self.name not in FUNCTIONS:
            raise ValueError(f"未注册的表达式函数：{self.name!r}")
        arity = _FUNCTION_ARITY[self.name]
        if len(self.args) != arity:
            raise ValueError(
                f"表达式函数 {self.name!r} 需要 {arity} 个参数，得到 {len(self.args)}"
            )

    def forward(self, env: EvalEnvironment) -> tuple[float, Gradient]:
        evaluator = FUNCTIONS[self.name]
        values: list[float] = []
        grads: list[Gradient] = []
        for arg in self.args:
            value, grad = arg.forward(env)
            values.append(value)
            grads.append(grad)
        result, partials = evaluator(tuple(values))
        grad: Gradient = {}
        for partial, child in zip(partials, grads):
            _merge(grad, child, float(partial))
        return result, grad

    def dependencies(self) -> frozenset[str]:
        keys: set[str] = set()
        for arg in self.args:
            keys |= arg.dependencies()
        return frozenset(keys)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "call",
            "name": self.name,
            "args": [arg.to_dict() for arg in self.args],
        }


# ---- 便捷构造 ---------------------------------------------------------------


def neg(arg: Expr) -> Expr:
    return Unary("neg", arg)


def exp(arg: Expr) -> Expr:
    return Unary("exp", arg)


def log(arg: Expr) -> Expr:
    return Unary("log", arg)


def sin(arg: Expr) -> Expr:
    return Unary("sin", arg)


def cos(arg: Expr) -> Expr:
    return Unary("cos", arg)


def tanh(arg: Expr) -> Expr:
    return Unary("tanh", arg)


def sqrt(arg: Expr) -> Expr:
    return Unary("sqrt", arg)


def abs_expr(arg: Expr) -> Expr:
    return Unary("abs", arg)


def add(*args: Expr) -> Expr:
    if not args:
        return Const(0.0)
    node = args[0]
    for other in args[1:]:
        node = Binary("add", node, other)
    return node


def sub(left: Expr, right: Expr) -> Expr:
    return Binary("sub", left, right)


def mul(*args: Expr) -> Expr:
    if not args:
        return Const(1.0)
    node = args[0]
    for other in args[1:]:
        node = Binary("mul", node, other)
    return node


def div(left: Expr, right: Expr) -> Expr:
    return Binary("div", left, right)


def pow_expr(base: Expr, exponent: Expr) -> Expr:
    return Binary("pow", base, exponent)


def clamp(arg: Expr, lo: float, hi: float) -> Expr:
    return FunctionCall("clamp", (arg, Const(lo), Const(hi)))


def call(name: str, *args: Expr) -> Expr:
    return FunctionCall(name, tuple(args))


def compare(op: str, left: Expr, right: Expr) -> Expr:
    return Compare(op, left, right)


def piecewise(branches: list[tuple[Expr, Expr]] | tuple[tuple[Expr, Expr], ...], otherwise: Expr) -> Expr:
    return Piecewise(tuple(branches), otherwise)


def from_dict(data: Mapping[str, Any]) -> Expr:
    """从 ``to_dict`` 结果重建表达式。"""
    node = data.get("node")
    if node == "const":
        return Const(data["value"])
    if node == "var":
        return VarRef(data["name"])
    if node == "dot":
        return DotVarRef(data["name"])
    if node == "param":
        return ParamRef(data["name"], data.get("default", 0.0))
    if node == "time":
        return TimeRef()
    if node == "input":
        return InputRef(data["name"])
    if node == "waveform":
        return WaveformRef(tuple((key, value) for key, value in data["spec"]))
    if node == "unary":
        return Unary(data["op"], from_dict(data["arg"]))
    if node == "binary":
        return Binary(data["op"], from_dict(data["left"]), from_dict(data["right"]))
    if node == "compare":
        return Compare(data["op"], from_dict(data["left"]), from_dict(data["right"]))
    if node == "call":
        return FunctionCall(
            data["name"], tuple(from_dict(arg) for arg in data.get("args", ()))
        )
    if node == "piecewise":
        return Piecewise(
            tuple(
                (from_dict(condition), from_dict(value))
                for condition, value in data.get("branches", ())
            ),
            from_dict(data["otherwise"]),
        )
    raise ValueError(f"未知表达式节点：{node!r}")
