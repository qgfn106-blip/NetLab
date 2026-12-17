"""Phase 3 Equation IR：表达式 AST 求值、自动微分与序列化测试。"""

import math

import pytest

from netlab.core.compiler.equations.expr import (
    Binary,
    Compare,
    Const,
    DotVarRef,
    EvalEnvironment,
    FunctionCall,
    InputRef,
    ParamRef,
    TimeRef,
    VarRef,
    WaveformRef,
    abs_expr,
    add,
    call,
    clamp,
    compare,
    cos,
    div,
    exp,
    from_dict,
    log,
    mul,
    neg,
    piecewise,
    pow_expr,
    sin,
    sqrt,
    sub,
    tanh,
)


def test_from_dict_round_trips_every_expression_node():
    x = VarRef("x")
    expressions = [
        Const(2.5),
        VarRef("x"),
        DotVarRef("x"),
        ParamRef("R", 10.0),
        TimeRef(),
        InputRef("src"),
        WaveformRef((("kind", "sine"), ("amp", 1.0))),
        neg(x),
        add(x, Const(1.0)),
        sub(x, Const(1.0)),
        mul(x, Const(2.0)),
        div(x, Const(2.0)),
        pow_expr(x, Const(2.0)),
        compare("gt", x, Const(0.0)),
        piecewise([(compare("gt", x, Const(0.0)), Const(1.0))], Const(-1.0)),
        call("clamp", x, Const(0.0), Const(1.0)),
    ]
    for expression in expressions:
        assert from_dict(expression.to_dict()) == expression


def test_unary_forward_and_derivatives():
    x = VarRef("x")
    env = EvalEnvironment(variables={"x": 2.0})
    cases = [
        (neg(x), -2.0, -1.0),
        (exp(x), math.exp(2.0), math.exp(2.0)),
        (log(x), math.log(2.0), 0.5),
        (sin(x), math.sin(2.0), math.cos(2.0)),
        (cos(x), math.cos(2.0), -math.sin(2.0)),
        (tanh(x), math.tanh(2.0), 1.0 - math.tanh(2.0) ** 2),
        (sqrt(x), math.sqrt(2.0), 0.5 / math.sqrt(2.0)),
        (abs_expr(x), 2.0, 1.0),
    ]
    for expression, expected_value, expected_derivative in cases:
        value, gradient = expression.forward(env)
        assert value == pytest.approx(expected_value)
        assert gradient["x:x"] == pytest.approx(expected_derivative)


def test_binary_div_pow_and_error_paths():
    x = VarRef("x")
    env = EvalEnvironment(variables={"x": 4.0})
    value, gradient = div(x, Const(2.0)).forward(env)
    assert value == pytest.approx(2.0)
    assert gradient["x:x"] == pytest.approx(0.5)

    value, gradient = pow_expr(x, Const(2.0)).forward(env)
    assert value == pytest.approx(16.0)
    assert gradient["x:x"] == pytest.approx(8.0)

    with pytest.raises(ValueError, match="分母为零"):
        div(x, Const(0.0)).forward(env)
    with pytest.raises(ValueError, match="负数非整数次幂"):
        pow_expr(Const(-1.0), Const(0.5)).forward(env)
    with pytest.raises(ValueError, match="未知二元运算"):
        Binary("bad", x, x).forward(env)
    with pytest.raises(ValueError, match="不是数值"):
        Const("not-a-number")


def test_param_time_and_waveform_forward():
    assert ParamRef("gain", 3.0).forward(EvalEnvironment(params={"gain": 2.5})) == (2.5, {})
    assert TimeRef().forward(EvalEnvironment(time=1.25)) == (1.25, {})

    with pytest.raises(ValueError, match="波形函数"):
        WaveformRef((("kind", "sine"),)).forward(EvalEnvironment())
    value, gradient = WaveformRef((("kind", "sine"), ("amp", 2.0))).forward(
        EvalEnvironment(
            time=1.0,
            waveform=lambda spec, time: spec["amp"] * math.sin(time),
        )
    )
    assert value == pytest.approx(2.0 * math.sin(1.0))
    assert gradient == {}


def test_function_call_forward_and_validation():
    x = VarRef("x")
    env = EvalEnvironment(variables={"x": 4.0})
    expression = clamp(add(x, Const(1.0)), 0.0, 2.0)
    value, _ = expression.forward(env)
    assert value == pytest.approx(2.0)
    assert expression.dependencies() == frozenset({"x:x"})

    with pytest.raises(ValueError, match="未注册"):
        FunctionCall("no_such_function", ())
    with pytest.raises(ValueError, match="需要"):
        FunctionCall("clamp", ())


def test_compare_and_piecewise_forward():
    x = VarRef("x")
    env = EvalEnvironment(variables={"x": 4.0})
    assert compare("lt", x, Const(5.0)).forward(env)[0] == 1.0
    assert compare("le", x, Const(4.0)).forward(env)[0] == 1.0
    assert compare("gt", x, Const(5.0)).forward(env)[0] == 0.0
    assert compare("ge", x, Const(4.0)).forward(env)[0] == 1.0
    assert compare("eq", x, Const(4.0)).forward(env)[0] == 1.0
    with pytest.raises(ValueError, match="未知比较"):
        Compare("bad", x, Const(0.0)).forward(env)

    matched = piecewise([(compare("lt", x, Const(5.0)), Const(10.0))], Const(20.0))
    assert matched.forward(env)[0] == 10.0
    fallback = piecewise([(compare("gt", x, Const(5.0)), Const(10.0))], Const(20.0))
    assert fallback.forward(env)[0] == 20.0


def test_add_mul_empty_identities():
    env = EvalEnvironment()
    assert add().forward(env)[0] == 0.0
    assert mul().forward(env)[0] == 1.0
