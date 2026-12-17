"""P3 Equation / Compiler 公共入口。

最小垂直切片：独立方程 IR、结构分析、线性装配与求解、Signal/Circuit
两种 EquationProvider，以及带指纹缓存的 EquationCompiler。它不改变现有
Engine 的默认求解路径，供适配器按需接入。
"""

from .assembly import AssembledSystem, assemble
from .backend import EquationSolveError, GaussianEliminationBackend, SolverResult, SparseLUBackend
from .compiler import (
    COMPILER_VERSION,
    DEFAULT_SOLVER_CONFIG,
    EXECUTION_PLAN,
    CompiledEquationModel,
    EquationCompiler,
    compile_equations,
    solve_equations,
)
from .expr import EvalEnvironment, Expr
from .ir import (
    Constraint,
    Equation,
    EquationContext,
    EquationDiagnostic,
    EquationProgram,
    Term,
    Variable,
    term_sum,
)
from .providers import (
    CircuitEquationProvider,
    EquationProvider,
    SignalEquationProvider,
    default_providers,
)
from .residual import ResidualEvaluation, ResidualSystem, is_nonlinear_expr
from .structural import SparseStructure, StructuralAnalysis, analyze_structure

__all__ = [
    "COMPILER_VERSION",
    "DEFAULT_SOLVER_CONFIG",
    "EXECUTION_PLAN",
    "AssembledSystem",
    "CircuitEquationProvider",
    "CompiledEquationModel",
    "Constraint",
    "Equation",
    "EquationCompiler",
    "EquationContext",
    "EquationDiagnostic",
    "EquationProgram",
    "EquationProvider",
    "EvalEnvironment",
    "Expr",
    "EquationSolveError",
    "GaussianEliminationBackend",
    "SignalEquationProvider",
    "ResidualEvaluation",
    "ResidualSystem",
    "SolverResult",
    "SparseLUBackend",
    "SparseStructure",
    "StructuralAnalysis",
    "Term",
    "Variable",
    "analyze_structure",
    "assemble",
    "compile_equations",
    "default_providers",
    "is_nonlinear_expr",
    "solve_equations",
    "term_sum",
]
