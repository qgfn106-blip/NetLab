"""P3 Equation Compiler：把 CompiledModel 编译为可求解的方程产物。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping, Sequence

from ..compiled_model import CompiledModel
from ...domain.instances import stable_fingerprint
from .assembly import AssembledSystem, assemble
from .backend import GaussianEliminationBackend, SolverResult, SparseLUBackend
from .ir import EquationContext, EquationDiagnostic, EquationProgram
from .providers import EquationProvider, default_providers
from .structural import SparseStructure, analyze_structure

COMPILER_VERSION = "equation-compiler/1.0.0"
DEFAULT_SOLVER_CONFIG: tuple[tuple[str, Any], ...] = (
    ("backend", "gaussian_elimination"),
    ("singularity_tolerance", 1.0e-12),
)
EXECUTION_PLAN: tuple[str, ...] = (
    "resolve_variables",
    "build_equations",
    "build_sparse_structure",
    "assemble_system",
    "solve_linear",
)


@dataclass(frozen=True)
class CompiledEquationModel:
    """一次方程编译的完整、不可变产物。"""

    model_fingerprint: str
    mode: str
    provider: str
    program: EquationProgram
    structure: SparseStructure
    system: AssembledSystem
    solver_config: tuple[tuple[str, Any], ...]
    diagnostics: tuple[EquationDiagnostic, ...]
    execution_plan: tuple[str, ...]
    context_fingerprint: str
    cache_key: str
    compiler_version: str = COMPILER_VERSION

    @classmethod
    def failure(
        cls,
        model: CompiledModel,
        *,
        code: str,
        message: str,
        provider: str = "",
    ) -> "CompiledEquationModel":
        """构造正式失败产物；失败必须是可诊断对象，不得用错误字典冒充产物。"""
        diagnostic = EquationDiagnostic(code=code, message=message, severity="error")
        structure = SparseStructure(variables=(), rows=(), column_count=0, nnz=0)
        program = EquationProgram(
            mode=model.mode,
            variables=(),
            equations=(),
            diagnostics=(diagnostic,),
        )
        system = AssembledSystem(matrix=(), rhs=(), variables=(), structure=structure)
        return cls(
            model_fingerprint=model.model_fingerprint,
            mode=model.mode,
            provider=provider,
            program=program,
            structure=structure,
            system=system,
            solver_config=DEFAULT_SOLVER_CONFIG,
            diagnostics=(diagnostic,),
            execution_plan=(),
            context_fingerprint="",
            cache_key="",
        )

    @property
    def has_errors(self) -> bool:
        return any(item.is_error for item in self.diagnostics)

    @property
    def variable_count(self) -> int:
        return len(self.program.variables)

    @property
    def equation_count(self) -> int:
        return len(self.program.equations)

    @property
    def errors(self) -> tuple[EquationDiagnostic, ...]:
        return tuple(item for item in self.diagnostics if item.is_error)

    @property
    def dependency_graph(self) -> dict[str, tuple[str, ...]]:
        """方程名 → 该方程依赖的变量名。"""

        return dict(self.structure.dependency_graph)

    def solve(self) -> SolverResult:
        if self.has_errors:
            messages = "；".join(item.message for item in self.errors)
            raise ValueError(f"方程编译存在错误，拒绝求解：{messages}")
        config = dict(self.solver_config)
        backend_name = str(config.get("backend", "gaussian_elimination"))
        backend_type = (
            SparseLUBackend if backend_name == "sparse_lu" else GaussianEliminationBackend
        )
        backend = backend_type(
            singularity_tolerance=float(config.get("singularity_tolerance", 1.0e-12))
        )
        result = backend.solve(self.system)
        if result.residual > float(config.get("residual_tolerance", 1.0e-9)):
            raise ValueError(
                f"线性求解残差 {result.residual:.3e} 超过阈值"
                f" {float(config.get('residual_tolerance', 1.0e-9)):.3e}"
            )
        return result

    def is_stale_for(self, model: CompiledModel) -> bool:
        """模型指纹与编译产物不一致时说明缓存产物已过期。"""

        return model.model_fingerprint != self.model_fingerprint

    def manifest(self) -> dict[str, Any]:
        return {
            "compiler_version": self.compiler_version,
            "model_fingerprint": self.model_fingerprint,
            "mode": self.mode,
            "provider": self.provider,
            "program": self.program.to_dict(),
            "structure": self.structure.to_dict(),
            "solver_config": dict(self.solver_config),
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "execution_plan": list(self.execution_plan),
            "context_fingerprint": self.context_fingerprint,
            "cache_key": self.cache_key,
        }


class EquationCompiler:
    """按 Model 指纹、提供者和上下文缓存编译产物。"""

    def __init__(
        self,
        providers: Sequence[EquationProvider] | None = None,
        *,
        max_cache_entries: int = 64,
    ) -> None:
        self.providers = tuple(providers) if providers is not None else default_providers()
        self.max_cache_entries = max(1, int(max_cache_entries))
        self._cache: dict[str, CompiledEquationModel] = {}

    def _provider_for(self, model: CompiledModel) -> EquationProvider | None:
        for provider in self.providers:
            if provider.supports(model):
                return provider
        return None

    def compile(
        self,
        model: CompiledModel,
        *,
        context: EquationContext | None = None,
        solver_options: Mapping[str, Any] | None = None,
    ) -> CompiledEquationModel:
        ctx = context or EquationContext(integration=model.integration)
        if ctx.integration is None:
            ctx = replace(ctx, integration=model.integration)
        provider = self._provider_for(model)
        config = dict(DEFAULT_SOLVER_CONFIG)
        if solver_options:
            config.update(solver_options)
        solver_config = tuple(sorted(config.items(), key=lambda item: item[0]))
        cache_key = stable_fingerprint(
            {
                "compiler_version": COMPILER_VERSION,
                "model": model.model_fingerprint,
                "model_compiler": model.compiler_version,
                "provider": provider.name if provider is not None else "",
                "context": ctx.fingerprint(),
                "solver": solver_config,
            }
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        if provider is None:
            program = EquationProgram(
                mode=model.mode,
                variables=(),
                equations=(),
                diagnostics=(
                    EquationDiagnostic(
                        code="unsupported_mode",
                        message=f"没有方程提供者支持模式 {model.mode!r}",
                    ),
                ),
            )
        else:
            program = provider.build(model, context=ctx)
        structural = analyze_structure(program)
        diagnostics = tuple(program.diagnostics) + tuple(structural.diagnostics)
        system = assemble(program, structural.structure)
        compiled = CompiledEquationModel(
            model_fingerprint=model.model_fingerprint,
            mode=model.mode,
            provider=provider.name if provider is not None else "",
            program=program,
            structure=structural.structure,
            system=system,
            solver_config=solver_config,
            diagnostics=diagnostics,
            execution_plan=EXECUTION_PLAN,
            context_fingerprint=ctx.fingerprint(),
            cache_key=cache_key,
        )
        self._cache[cache_key] = compiled
        while len(self._cache) > self.max_cache_entries:
            oldest = next(iter(self._cache))
            del self._cache[oldest]
        return compiled

    def solve(
        self,
        model: CompiledModel,
        *,
        context: EquationContext | None = None,
        solver_options: Mapping[str, Any] | None = None,
    ) -> SolverResult:
        return self.compile(model, context=context, solver_options=solver_options).solve()

    def solve_step(
        self,
        model: CompiledModel,
        *,
        time: float = 0.0,
        dt: float | None = None,
        state: Mapping[str, float] | None = None,
        integration: str | None = None,
        solver_options: Mapping[str, Any] | None = None,
    ) -> SolverResult:
        pairs = tuple(state.items()) if state is not None else ()
        return self.solve(
            model,
            context=EquationContext(
                time=time, dt=dt, state=pairs, integration=integration
            ),
            solver_options=solver_options,
        )

    def clear_cache(self) -> None:
        self._cache.clear()

    @property
    def cache_size(self) -> int:
        return len(self._cache)


def compile_equations(
    model: CompiledModel,
    *,
    context: EquationContext | None = None,
    solver_options: Mapping[str, Any] | None = None,
    compiler: EquationCompiler | None = None,
) -> CompiledEquationModel:
    """便捷函数；未提供 compiler 时创建一次性编译器。"""

    active = compiler or EquationCompiler()
    return active.compile(model, context=context, solver_options=solver_options)


def solve_equations(
    model: CompiledModel,
    *,
    context: EquationContext | None = None,
    solver_options: Mapping[str, Any] | None = None,
    compiler: EquationCompiler | None = None,
) -> SolverResult:
    return compile_equations(
        model,
        context=context,
        solver_options=solver_options,
        compiler=compiler,
    ).solve()
