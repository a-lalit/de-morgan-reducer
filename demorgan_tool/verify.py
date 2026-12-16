"""Truth tables, equivalence, and gate-level simulation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from demorgan_tool.expr import And, Const, Expr, Not, Or, Var, variables

if TYPE_CHECKING:
    from demorgan_tool.circuit import Circuit


def evaluate(expr: Expr, env: dict[str, int]) -> int:
    """Evaluate ``expr`` under a complete 0/1 assignment."""
    if isinstance(expr, Var):
        if expr.name not in env:
            raise KeyError(f"missing input {expr.name}")
        return 1 if int(env[expr.name]) else 0
    if isinstance(expr, Const):
        return 1 if expr.value else 0
    if isinstance(expr, Not):
        return 1 - evaluate(expr.expr, env)
    if isinstance(expr, And):
        for arg in expr.args:
            if not evaluate(arg, env):
                return 0
        return 1
    if isinstance(expr, Or):
        for arg in expr.args:
            if evaluate(arg, env):
                return 1
        return 0
    raise TypeError(f"not an expression: {type(expr)!r}")


def _union_names(a: Expr, b: Expr) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for name in variables(a) + variables(b):
        if name not in seen:
            seen.add(name)
            names.append(name)
    return names


def equivalent(a: Expr, b: Expr, limit: int = 14) -> tuple[bool, bool, int]:
    """Compare truth tables.

    Returns ``(equal, skipped, rows)``. When the union of variables is longer
    than ``limit``, the check is skipped: ``(True, True, 0)``. Callers must
    say so; a skip is not a silent pass.
    """
    names = _union_names(a, b)
    if len(names) > limit:
        return (True, True, 0)
    rows = 1 << len(names)
    for mask in range(rows):
        env = {names[i]: (mask >> i) & 1 for i in range(len(names))}
        if evaluate(a, env) != evaluate(b, env):
            return (False, False, rows)
    return (True, False, rows)


def simulate(circuit: "Circuit", env: dict[str, int]) -> int:
    """Simulate ``circuit`` in topological order. Missing inputs raise."""
    nets: dict[str, int] = {}
    for name in circuit.inputs:
        if name not in env:
            raise KeyError(f"missing input {name}")
        nets[name] = 1 if int(env[name]) else 0
    for gate in circuit.gates:
        vals: list[int] = []
        for net in gate.inputs:
            if net not in nets:
                raise KeyError(f"missing input {net}")
            vals.append(nets[net])
        kind = gate.type
        if kind == "AND":
            nets[gate.output] = 1 if all(vals) else 0
        elif kind == "OR":
            nets[gate.output] = 1 if any(vals) else 0
        elif kind == "NOT":
            nets[gate.output] = 1 - vals[0]
        elif kind == "BUF":
            nets[gate.output] = vals[0]
        elif kind == "TIE0":
            nets[gate.output] = 0
        elif kind == "TIE1":
            nets[gate.output] = 1
        else:
            raise ValueError(f"unknown gate type {kind}")
    out = circuit.outputs[0]
    if out not in nets:
        raise KeyError(f"missing output {out}")
    return nets[out]
