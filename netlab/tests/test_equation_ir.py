"""P3 Equation IR / 结构分析 / 装配测试。"""

from __future__ import annotations

import pytest

from netlab.core.equation import (
    AssembledSystem,
    Equation,
    EquationProgram,
    GaussianEliminationBackend,
    SparseLUBackend,
    Term,
    Variable,
    analyze_structure,
    assemble,
)


def _program() -> EquationProgram:
    return EquationProgram(
        mode="test",
        variables=(Variable("x", "unknown"), Variable("y", "unknown")),
        equations=(
            Equation("eq-x", (Term("x", 2.0), Term("y", 1.0)), rhs=5.0),
            Equation("eq-y", (Term("x", -1.0), Term("y", 1.0)), rhs=1.0),
        ),
    )


def test_program_is_deterministic_and_fingerprintable() -> None:
    first = _program()
    second = _program()
    assert first == second
    assert first.fingerprint() == second.fingerprint()
    assert first.variable_names == ("x", "y")
    assert first.equation_names == ("eq-x", "eq-y")


def test_structural_analysis_builds_sparse_rows() -> None:
    analysis = analyze_structure(_program())
    assert analysis.diagnostics == ()
    assert analysis.structure.column_count == 2
    assert analysis.structure.rows == ((0, 1), (0, 1))
    assert analysis.structure.nnz == 4
    assert analysis.structure.dependency_graph == (
        ("eq-x", ("x", "y")),
        ("eq-y", ("x", "y")),
    )
    assert analysis.degree_of_freedom == 0


def test_assembly_and_gaussian_solve() -> None:
    analysis = analyze_structure(_program())
    system = assemble(_program(), analysis.structure)
    assert isinstance(system, AssembledSystem)
    result = GaussianEliminationBackend().solve(system)
    assert result.value("x") == pytest.approx(4.0 / 3.0)
    assert result.value("y") == pytest.approx(7.0 / 3.0)
    assert result.residual == pytest.approx(0.0, abs=1.0e-12)


def test_sparse_lu_backend_matches_gaussian() -> None:
    analysis = analyze_structure(_program())
    system = assemble(_program(), analysis.structure)
    result = SparseLUBackend().solve(system)
    assert result.value("x") == pytest.approx(4.0 / 3.0)
    assert result.value("y") == pytest.approx(7.0 / 3.0)
    assert result.method == "sparse_lu"
    assert result.residual == pytest.approx(0.0, abs=1.0e-12)


def test_unknown_variable_is_reported() -> None:
    program = EquationProgram(
        mode="test",
        variables=(Variable("x", "unknown"),),
        equations=(Equation("bad", (Term("x", 1.0), Term("z", 1.0)), rhs=0.0),),
    )
    analysis = analyze_structure(program)
    assert [item.code for item in analysis.diagnostics] == ["unknown_variable"]
    assert analysis.errors[0].variable == "z"
    assert analysis.errors[0].equation == "bad"
