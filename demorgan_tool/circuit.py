"""Multi-input gate graph from a Boolean expression."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from demorgan_tool.expr import And, Const, Expr, Not, Or, Var, flatten, print_expr, variables

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


@dataclass
class Gate:
    id: str
    type: str
    inputs: list[str]
    output: str


@dataclass
class Circuit:
    module: str
    expression: str
    inputs: list[str]
    outputs: list[str]
    gates: list[Gate] = field(default_factory=list)


def _check_ident(name: str, what: str) -> None:
    if not isinstance(name, str) or not _IDENT.fullmatch(name):
        raise ValueError(f"invalid {what} {name!r}")


def _choose_output(base: str, used: set[str]) -> str:
    if base not in used:
        return base
    n = 2
    while f"{base}{n}" in used:
        n += 1
    return f"{base}{n}"


def _canon(expr: Expr) -> tuple:
    if isinstance(expr, Var):
        return ("v", expr.name)
    if isinstance(expr, Const):
        return ("c", expr.value)
    if isinstance(expr, Not):
        return ("n", _canon(expr.expr))
    if isinstance(expr, And):
        return ("a", tuple(_canon(arg) for arg in expr.args))
    if isinstance(expr, Or):
        return ("o", tuple(_canon(arg) for arg in expr.args))
    raise TypeError(f"not an expression: {type(expr)!r}")


def build_circuit(
    expr: Expr,
    module: str = "circuit",
    output_name: str = "F",
    style: str = "ascii",
) -> Circuit:
    """Build a topological gate netlist for ``expr``."""
    _check_ident(module, "module name")
    _check_ident(output_name, "output name")
    expr = flatten(expr)
    inputs = variables(expr)
    nets: set[str] = set(inputs)
    ids: set[str] = set()
    gates: list[Gate] = []
    memo: dict[tuple, str] = {}
    counters = {"and": 0, "or": 0, "not": 0, "buf": 0}

    def add_gate(gtype: str, input_nets: list[str], preferred: str) -> Gate:
        k = 1
        while True:
            cand = preferred if k == 1 else f"{preferred}_{k}"
            if cand not in ids and cand not in nets:
                ids.add(cand)
                nets.add(cand)
                gate = Gate(id=cand, type=gtype, inputs=list(input_nets), output=cand)
                gates.append(gate)
                return gate
            k += 1

    def build(node: Expr) -> str:
        key = _canon(node)
        if key in memo:
            return memo[key]
        if isinstance(node, Var):
            memo[key] = node.name
            return node.name
        if isinstance(node, Const):
            gtype = "TIE1" if node.value else "TIE0"
            preferred = "tie1" if node.value else "tie0"
            gate = add_gate(gtype, [], preferred)
            memo[key] = gate.output
            return gate.output
        if isinstance(node, Not):
            src = build(node.expr)
            if isinstance(node.expr, Var):
                preferred = f"n_{node.expr.name}"
            else:
                counters["not"] += 1
                preferred = f"n{counters['not']}"
            gate = add_gate("NOT", [src], preferred)
            memo[key] = gate.output
            return gate.output
        if isinstance(node, (And, Or)):
            srcs = [build(arg) for arg in node.args]
            if len(srcs) < 2:
                raise ValueError("AND/OR gates need at least two inputs")
            if isinstance(node, And):
                counters["and"] += 1
                preferred = f"and{counters['and']}"
                gtype = "AND"
            else:
                counters["or"] += 1
                preferred = f"or{counters['or']}"
                gtype = "OR"
            gate = add_gate(gtype, srcs, preferred)
            memo[key] = gate.output
            return gate.output
        raise TypeError(f"not an expression: {type(node)!r}")

    if isinstance(expr, Var):
        counters["buf"] += 1
        preferred = f"buf{counters['buf']}"
        out_name = _choose_output(output_name, nets)
        k = 1
        while True:
            cand = preferred if k == 1 else f"{preferred}_{k}"
            if cand not in ids and cand not in nets and cand != out_name:
                ids.add(cand)
                break
            k += 1
        nets.add(out_name)
        gates.append(Gate(id=cand, type="BUF", inputs=[expr.name], output=out_name))
    else:
        build(expr)
        root = gates[-1]
        nets.discard(root.output)
        out_name = _choose_output(output_name, nets)
        nets.add(out_name)
        root.output = out_name

    return Circuit(
        module=module,
        expression=print_expr(expr, style),
        inputs=list(inputs),
        outputs=[out_name],
        gates=gates,
    )
