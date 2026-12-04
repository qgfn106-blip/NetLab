"""P3 结构分析：稀疏结构、自由度与基础一致性检查。"""

from __future__ import annotations

from dataclasses import dataclass

from .ir import EquationDiagnostic, EquationProgram


@dataclass(frozen=True)
class SparseStructure:
    """按方程行组织的变量索引结构；rows 中只存非零列。"""

    variables: tuple[str, ...]
    rows: tuple[tuple[int, ...], ...]
    column_count: int
    nnz: int
    dependency_graph: tuple[tuple[str, tuple[str, ...]], ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "variables": list(self.variables),
            "rows": [list(row) for row in self.rows],
            "column_count": self.column_count,
            "nnz": self.nnz,
            "dependency_graph": [
                [name, list(variables)] for name, variables in self.dependency_graph
            ],
        }


@dataclass(frozen=True)
class StructuralAnalysis:
    structure: SparseStructure
    diagnostics: tuple[EquationDiagnostic, ...]
    variable_count: int
    equation_count: int
    degree_of_freedom: int

    @property
    def errors(self) -> tuple[EquationDiagnostic, ...]:
        return tuple(item for item in self.diagnostics if item.is_error)


def analyze_structure(program: EquationProgram) -> StructuralAnalysis:
    """建立稀疏结构；重复变量、未知变量引用会变成可定位诊断。"""

    diagnostics: list[EquationDiagnostic] = []
    variables = program.variable_names
    index: dict[str, int] = {}
    for position, name in enumerate(variables):
        if name in index:
            diagnostics.append(
                EquationDiagnostic(
                    code="duplicate_variable",
                    message=f"变量 {name!r} 重复定义",
                    variable=name,
                )
            )
            continue
        index[name] = position

    rows: list[tuple[int, ...]] = []
    for equation in program.equations:
        columns: list[int] = []
        for variable in equation.variables:
            if variable not in index:
                diagnostics.append(
                    EquationDiagnostic(
                        code="unknown_variable",
                        message=f"方程 {equation.name!r} 引用了未注册变量 {variable!r}",
                        component=equation.component,
                        variable=variable,
                        equation=equation.name,
                    )
                )
                continue
            columns.append(index[variable])
        rows.append(tuple(sorted(set(columns))))

    structure = SparseStructure(
        variables=variables,
        rows=tuple(rows),
        column_count=len(variables),
        nnz=sum(len(row) for row in rows),
        dependency_graph=tuple(
            (equation.name, equation.variables) for equation in program.equations
        ),
    )
    return StructuralAnalysis(
        structure=structure,
        diagnostics=tuple(diagnostics),
        variable_count=len(variables),
        equation_count=len(program.equations),
        degree_of_freedom=len(variables) - len(program.equations),
    )
