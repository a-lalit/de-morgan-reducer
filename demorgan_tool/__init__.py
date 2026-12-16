"""De Morgan reducer and gate-level circuit generator."""

from demorgan_tool.demorgan import format_step, is_nnf, reduce
from demorgan_tool.expr import And, Const, Expr, Not, Or, Var, flatten, print_expr, variables
from demorgan_tool.parser import ParseError, caret_view, parse
from demorgan_tool.pipeline import run

__all__ = [
    "And",
    "Const",
    "Expr",
    "Not",
    "Or",
    "ParseError",
    "Var",
    "caret_view",
    "flatten",
    "format_step",
    "is_nnf",
    "parse",
    "print_expr",
    "reduce",
    "run",
    "variables",
]

__version__ = "1.0.0"
