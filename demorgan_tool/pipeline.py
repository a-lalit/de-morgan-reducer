"""One ``run`` entry point shared by the CLI and the GUI."""

from __future__ import annotations

from demorgan_tool.circuit import build_circuit
from demorgan_tool.demorgan import reduce
from demorgan_tool.emit import emit_dot, emit_json, emit_verilog
from demorgan_tool.expr import Expr, print_expr, variables
from demorgan_tool.parser import ParseError, caret_view, parse
from demorgan_tool.qm import MinimizeError
from demorgan_tool.qm import minimize as qm_minimize
from demorgan_tool.render import render_svg
from demorgan_tool.verify import equivalent, evaluate, simulate

_VERIFY_LIMIT = 14


def _fail(error: str, caret: str = "", position: int | None = None) -> dict:
    return {"ok": False, "error": error, "caret": caret, "position": position}


def _internal(message: str) -> dict:
    text = message if message.startswith("Internal error") else "Internal error: " + message
    return _fail(text)


def run(
    source: str,
    *,
    mode: str = "single",
    style: str = "ascii",
    minimize_expr: bool = False,
    minimize: bool = False,
    max_vars: int = 10,
    module: str = "circuit",
    output_name: str = "F",
    verify: bool = True,
    nnf_circuit: bool = False,
) -> dict:
    """Parse, rewrite, optionally minimize, emit, and verify.

    ``minimize`` and ``minimize_expr`` both enable Quine-McCluskey. The
    longer name exists so callers are not forced to shadow the function.
    """
    do_min = bool(minimize or minimize_expr)
    try:
        parsed = parse(source, mode=mode)
    except ParseError as exc:
        return {
            "ok": False,
            "error": exc.message,
            "caret": caret_view(source, exc.position, exc.message),
            "position": exc.position,
        }

    nnf_expr, steps = reduce(parsed, style=style)
    names = variables(parsed)
    nvars = len(names)
    minimized_expr: Expr | None = None
    minimize_error: str | None = None
    if do_min:
        try:
            minimized_expr = qm_minimize(nnf_expr, limit=max_vars)
        except MinimizeError as exc:
            minimize_error = str(exc)

    use_min = minimized_expr is not None and not nnf_circuit
    circuit_expr = minimized_expr if use_min else nnf_expr
    circuit_from = "minimized" if use_min else "nnf"
    try:
        circuit = build_circuit(
            circuit_expr,
            module=module,
            output_name=output_name,
            style=style,
        )
    except ValueError as exc:
        return _fail(str(exc))

    verilog = emit_verilog(circuit)
    js = emit_json(circuit)
    dot = emit_dot(circuit)
    svg = render_svg(circuit)

    steps_checked = 0
    rows = 0
    circuit_checked = False
    if not verify:
        verification = {
            "status": "skipped",
            "message": "Verification disabled",
            "rows": 0,
            "steps_checked": 0,
            "circuit_checked": False,
        }
    elif nvars > _VERIFY_LIMIT:
        verification = {
            "status": "skipped",
            "message": (
                f"Verification skipped: {nvars} variables exceeds the "
                f"exhaustive limit of {_VERIFY_LIMIT}"
            ),
            "rows": 0,
            "steps_checked": 0,
            "circuit_checked": False,
        }
    else:
        prev = parsed
        for step in steps:
            equal, skip, _row = equivalent(prev, step.expr, limit=_VERIFY_LIMIT)
            if skip:
                return _internal("verification was skipped inside the variable limit")
            if not equal:
                return _internal(
                    f"step {step.number} ({step.rule}) changed the truth table"
                )
            steps_checked += 1
            prev = step.expr
        equal, skip, rows = equivalent(parsed, nnf_expr, limit=_VERIFY_LIMIT)
        if skip or not equal:
            return _internal("NNF does not match the original expression")
        if minimized_expr is not None:
            equal, skip, rows = equivalent(parsed, minimized_expr, limit=_VERIFY_LIMIT)
            if skip or not equal:
                return _internal("minimized expression does not match the original")
        all_names = list(names)
        for name in circuit.inputs:
            if name not in all_names:
                all_names.append(name)
        if len(all_names) > _VERIFY_LIMIT:
            verification = {
                "status": "skipped",
                "message": (
                    f"Verification skipped: {len(all_names)} variables exceeds "
                    f"the exhaustive limit of {_VERIFY_LIMIT}"
                ),
                "rows": 0,
                "steps_checked": steps_checked,
                "circuit_checked": False,
            }
        else:
            total = 1 << len(all_names)
            rows = total
            for mask in range(total):
                env = {all_names[i]: (mask >> i) & 1 for i in range(len(all_names))}
                try:
                    got = simulate(circuit, env)
                    expect = evaluate(parsed, env)
                except Exception as exc:  # pragma: no cover - surfaced as internal
                    return _internal(f"circuit simulation failed: {exc}")
                if got != expect:
                    return _internal(
                        "circuit simulation does not match the original expression"
                    )
            circuit_checked = True
            verification = {
                "status": "pass",
                "message": (
                    f"Verification passed ({rows} rows, "
                    f"{steps_checked} steps, circuit checked)"
                ),
                "rows": rows,
                "steps_checked": steps_checked,
                "circuit_checked": circuit_checked,
            }

    return {
        "ok": True,
        "input": source,
        "parsed": print_expr(parsed, style),
        "steps": [step.as_dict() for step in steps],
        "nnf": print_expr(nnf_expr, style),
        "minimized": print_expr(minimized_expr, style) if minimized_expr is not None else None,
        "minimize_error": minimize_error,
        "circuit_from": circuit_from,
        "circuit": circuit,
        "verilog": verilog,
        "json": js,
        "dot": dot,
        "svg": svg,
        "verification": verification,
        "variables": names,
    }
