"""P3 方程装配：把 EquationProgram 装配为稠密线性系统。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .ir import EquationProgram, term_sum
from .structural import SparseStructure


@dataclass(frozen=True)
class AssembledSystem:
    """A x = b 的不可变快照；variables 给出列顺序。"""

    matrix: tuple[tuple[float, ...], ...]
    rhs: tuple[float, ...]
    variables: tuple[str, ...]
    structure: SparseStructure

    def to_dict(self) -> dict[str, Any]:
        return {
            "matrix": [list(row) for row in self.matrix],
            "rhs": list(self.rhs),
            "variables": list(self.variables),
            "structure": self.structure.to_dict(),
        }


def assemble(program: EquationProgram, structure: SparseStructure) -> AssembledSystem:
    """按稀疏结构装配；同一变量在多行中重复出现时系数相加。"""

    position = {name: index for index, name in enumerate(structure.variables)}
    width = structure.column_count
    matrix: list[list[float]] = []
    for equation in program.equations:
        row = [0.0] * width
        for variable, coefficient in term_sum(equation.terms).items():
            column = position.get(variable)
            if column is not None:
                row[column] += coefficient
        matrix.append(row)
    return AssembledSystem(
        matrix=tuple(tuple(row) for row in matrix),
        rhs=tuple(equation.rhs for equation in program.equations),
        variables=structure.variables,
        structure=structure,
    )
