"""Boolean expression AST and printers.

Precedence, high to low: NOT (2), AND (1), OR (0). Atoms are 3.
A child is parenthesized only when its precedence is strictly lower than
its parent's.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Union


@dataclass(frozen=True)
class Var:
    name: str


@dataclass(frozen=True)
class Const:
    value: int

    def __post_init__(self) -> None:
        if self.value not in (0, 1):
            raise ValueError(f"constant must be 0 or 1, got {self.value}")


@dataclass(frozen=True)
class Not:
    expr: "Expr"


@dataclass(frozen=True)
class And:
    args: tuple["Expr", ...]

    def __post_init__(self) -> None:
        if not isinstance(self.args, tuple):
            object.__setattr__(self, "args", tuple(self.args))


@dataclass(frozen=True)
class Or:
    args: tuple["Expr", ...]

    def __post_init__(self) -> None:
        if not isinstance(self.args, tuple):
            object.__setattr__(self, "args", tuple(self.args))


Expr = Union[Var, Const, Not, And, Or]


def flatten(expr: Expr) -> Expr:
    """Merge nested AND into AND and nested OR into OR.

    A one-child AND or OR collapses to that child. Associativity is not a
    De Morgan step; callers flatten on parse and after every rewrite.
    """
    if isinstance(expr, Not):
        return Not(flatten(expr.expr))
    if isinstance(expr, (And, Or)):
        cls = type(expr)
        merged: list[Expr] = []
        for arg in expr.args:
            flat = flatten(arg)
            if isinstance(flat, cls):
                merged.extend(flat.args)
            else:
                merged.append(flat)
        if len(merged) == 1:
            return merged[0]
        return cls(tuple(merged))
    return expr


def variables(expr: Expr) -> list[str]:
    """Variable names in first-appearance order."""
    seen: set[str] = set()
    order: list[str] = []

    def walk(node: Expr) -> None:
        if isinstance(node, Var):
            if node.name not in seen:
                seen.add(node.name)
                order.append(node.name)
        elif isinstance(node, Not):
            walk(node.expr)
        elif isinstance(node, (And, Or)):
            for arg in node.args:
                walk(arg)

    walk(expr)
    return order


def _prec(expr: Expr) -> int:
    if isinstance(expr, Not):
        return 2
    if isinstance(expr, And):
        return 1
    if isinstance(expr, Or):
        return 0
    return 3


def _all_single_char_names(expr: Expr) -> bool:
    return all(len(name) == 1 for name in variables(expr))


def print_expr(expr: Expr, style: str = "ascii") -> str:
    """Print ``expr`` in ``ascii``, ``verilog``, or ``overbar`` style."""
    if style not in ("ascii", "verilog", "overbar"):
        raise ValueError(f"unknown style {style!r}")
    return _fmt(expr, style, -1)


def _fmt(expr: Expr, style: str, parent_prec: int) -> str:
    inner = _fmt_inner(expr, style)
    if _prec(expr) < parent_prec:
        return f"({inner})"
    return inner


def _fmt_inner(expr: Expr, style: str) -> str:
    if isinstance(expr, Var):
        return expr.name
    if isinstance(expr, Const):
        return str(expr.value)
    if isinstance(expr, Not):
        return _fmt_not(expr, style)
    if isinstance(expr, And):
        return _fmt_and(expr, style)
    if isinstance(expr, Or):
        return _fmt_or(expr, style)
    raise TypeError(f"not an expression: {type(expr)!r}")


def _fmt_not(expr: Not, style: str) -> str:
    child = expr.expr
    if style == "overbar":
        if isinstance(child, (And, Or)):
            return f"({_fmt(child, style, -1)})'"
        return _fmt(child, style, -1) + "'"
    return "!" + _fmt(child, style, 2)


def _fmt_and(expr: And, style: str) -> str:
    parts = [_fmt(arg, style, 1) for arg in expr.args]
    if style == "overbar":
        if _all_single_char_names(expr):
            return "".join(parts)
        return " \u00b7 ".join(parts)
    sep = " && " if style == "verilog" else " & "
    return sep.join(parts)


def _fmt_or(expr: Or, style: str) -> str:
    parts = [_fmt(arg, style, 0) for arg in expr.args]
    if style == "overbar":
        sep = " + "
    elif style == "verilog":
        sep = " || "
    else:
        sep = " | "
    return sep.join(parts)


def walk(expr: Expr) -> Iterable[Expr]:
    """Preorder traversal."""
    yield expr
    if isinstance(expr, Not):
        yield from walk(expr.expr)
    elif isinstance(expr, (And, Or)):
        for arg in expr.args:
            yield from walk(arg)
