"""Phase 3 Step C1：Component Equation Contributors 的接口契约测试。"""

from types import SimpleNamespace

from netlab.core.compiler.equations.contributors import (
    ContributionContext,
    contributor_kinds,
    get_contributor,
)


def test_registry_covers_twelve_component_kinds():
    assert set(contributor_kinds()) == {
        "resistor",
        "capacitor",
        "inductor",
        "vsource",
        "isource",
        "vcvs",
        "vccs",
        "switch",
        "diode",
        "zener",
        "opamp",
        "comparator",
    }


def test_contributor_interface_shape():
    for kind in contributor_kinds():
        contributor = get_contributor(kind)
        assert contributor is not None
        for method in (
            "declare_variables",
            "contribute_residuals",
            "initial_conditions",
            "describe_capabilities",
        ):
            assert callable(getattr(contributor, method)), (kind, method)


def test_resistor_contributes_opposite_node_currents():
    element = SimpleNamespace(id="R1", a="n1", b="n2", params={"R": 1000.0})
    from netlab.core.compiler.equations.contributors import NodeCurrent

    contributions = get_contributor("resistor").contribute_residuals(
        element, ContributionContext()
    )
    assert len(contributions) == 2
    assert all(isinstance(item, NodeCurrent) for item in contributions)
    assert contributions[0].node == "n1" and contributions[1].node == "n2"


def test_circuit_provider_wires_contributor_residuals_for_diode():
    from netlab.core.equation import EquationCompiler
    from netlab.core.model import Model
    from netlab.core.model.templates import build_template

    payload = build_template("rc_step")
    payload["edges"][1]["kind"] = "diode"
    compiled = EquationCompiler().compile(Model.from_payload(payload).compile())
    assert not compiled.has_errors
    assert len(compiled.program.residuals) > 0
    assert all(item.component for item in compiled.program.residuals)
