"""De Morgan rewrite engine.

Each step rewrites the outermost, leftmost NOT to which a rule applies,
then flattens associative AND/OR nests. Nothing else is simplified.
"""

from __future__ import annotations

from dataclasses import dataclass

from demorgan_tool.expr import And, Const, Expr, Not, Or, Var, flatten, print_expr


@dataclass
class Step:
    number: int
    rule: str
    rule_name: str
    before: str
    after: str
    expression: str
    expr: Expr

    def as_dict(self) -> dict[str, object]:
        return {
            "number": self.number,
            "rule": self.rule,
            "rule_name": self.rule_name,
            "before": self.before,
            "after": self.after,
            "expression": self.expression,
        }


def format_step(step: Step) -> str:
    return f"{step.number}. {step.rule}, {step.rule_name}: {step.expression}"


def is_nnf(expr: Expr) -> bool:
    """True when every NOT applies directly to a variable."""
    if isinstance(expr, Not):
        return isinstance(expr.expr, Var)
    if isinstance(expr, (And, Or)):
        return all(is_nnf(arg) for arg in expr.args)
    return True


def _apply(expr: Expr) -> tuple[Expr, str, str] | None:
    """Return the rewritten node, rule id, and rule name, if a rule applies."""
    if not isinstance(expr, Not):
        return None
    child = expr.expr
    if isinstance(child, And):
        return Or(tuple(Not(arg) for arg in child.args)), "R1", "NOT over AND"
    if isinstance(child, Or):
        return And(tuple(Not(arg) for arg in child.args)), "R2", "NOT over OR"
    if isinstance(child, Not):
        return child.expr, "R3", "double negation"
    if isinstance(child, Const):
        return Const(0 if child.value else 1), "R4", "constants"
    return None


def _rewrite_one(
    expr: Expr,
) -> tuple[Expr, Expr, Expr, str, str] | None:
    """Outermost, leftmost applicable NOT.

    Returns ``(new_tree, before_node, after_node, rule, rule_name)``.
    ``new_tree`` is not yet flattened into its parent.
    """
    applied = _apply(expr)
    if applied is not None:
        after, rule, name = applied
        return after, expr, after, rule, name
    if isinstance(expr, Not):
        inner = _rewrite_one(expr.expr)
        if inner is None:
            return None
        new_child, before, after, rule, name = inner
        return Not(new_child), before, after, rule, name
    if isinstance(expr, (And, Or)):
        for index, child in enumerate(expr.args):
            inner = _rewrite_one(child)
            if inner is None:
                continue
            new_child, before, after, rule, name = inner
            args = list(expr.args)
            args[index] = new_child
            return type(expr)(tuple(args)), before, after, rule, name
        return None
    return None


def reduce(expr: Expr, style: str = "ascii") -> tuple[Expr, list[Step]]:
    """Apply De Morgan rules until the expression is in NNF.

    Raises ``RuntimeError`` if a rewrite does not change the printed form.
    """
    current = flatten(expr)
    steps: list[Step] = []
    seen = {print_expr(current, style)}
    guard = 0
    while True:
        found = _rewrite_one(current)
        if found is None:
            break
        new_tree, before_node, after_node, rule, rule_name = found
        after_flat = flatten(after_node)
        new_full = flatten(new_tree)
        printed = print_expr(new_full, style)
        if printed in seen:
            raise RuntimeError("De Morgan rewrite made no progress: " + printed)
        seen.add(printed)
        guard += 1
        if guard > 10000:
            raise RuntimeError("De Morgan rewrite exceeded 10000 steps")
        steps.append(
            Step(
                number=len(steps) + 1,
                rule=rule,
                rule_name=rule_name,
                before=print_expr(before_node, style),
                after=print_expr(after_flat, style),
                expression=printed,
                expr=new_full,
            )
        )
        current = new_full
    return current, steps
