"""Command-line front end."""

from __future__ import annotations

import argparse
import os
import sys

from demorgan_tool.pipeline import run


def _write(path: str, text: str) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _print_success(result: dict, minimize: bool) -> None:
    for raw in result["steps"]:
        print(f"{raw['number']}. {raw['rule']}, {raw['rule_name']}: {raw['expression']}")
    print()
    print(f"NNF: {result['nnf']}")
    if minimize:
        print()
        print("Minimized (Quine-McCluskey):")
        if result["minimize_error"]:
            print(result["minimize_error"])
        else:
            print(result["minimized"])
    ver = result["verification"]
    print()
    print(f"Verification: {ver['status']}: {ver['message']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="demorgan_tool",
        description="Apply De Morgan's laws step by step and emit a gate circuit.",
    )
    parser.add_argument("expr", nargs="?", help="Boolean expression to reduce")
    parser.add_argument("--mode", choices=("single", "multi"), default="single")
    parser.add_argument(
        "--style",
        choices=("ascii", "verilog", "overbar"),
        default="ascii",
        help="How expressions are printed",
    )
    parser.add_argument("--minimize", action="store_true", help="Run Quine-McCluskey")
    parser.add_argument(
        "--out",
        metavar="DIR",
        help="Write circuit.svg, circuit.v, circuit.json, and circuit.dot",
    )
    parser.add_argument("--svg", metavar="PATH", help="Write the SVG schematic")
    parser.add_argument("--verilog", metavar="PATH", help="Write the Verilog netlist")
    parser.add_argument("--json", metavar="PATH", help="Write the JSON netlist")
    parser.add_argument("--dot", metavar="PATH", help="Write the Graphviz DOT file")
    parser.add_argument("--module", default="circuit")
    parser.add_argument("--output-name", default="F")
    parser.add_argument("--no-verify", action="store_true")
    parser.add_argument(
        "--nnf-circuit",
        action="store_true",
        help="Build the circuit from NNF even when minimization succeeds",
    )
    parser.add_argument("--max-vars", type=int, default=10, help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.expr is None:
        try:
            from demorgan_tool.gui import main as gui_main

            gui_main()
        except ImportError:
            print(
                "Tkinter is not available. The GUI needs Tk (python3-tk). "
                'Use: python -m demorgan_tool "EXPR"',
                file=sys.stderr,
            )
            return 2
        return 0

    result = run(
        args.expr,
        mode=args.mode,
        style=args.style,
        minimize=args.minimize,
        max_vars=args.max_vars,
        module=args.module,
        output_name=args.output_name,
        verify=not args.no_verify,
        nnf_circuit=args.nnf_circuit,
    )
    if not result["ok"]:
        text = result.get("caret") or result.get("error") or "error"
        print(text, file=sys.stderr)
        return 1

    _print_success(result, args.minimize)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        _write(os.path.join(args.out, "circuit.svg"), result["svg"])
        _write(os.path.join(args.out, "circuit.v"), result["verilog"])
        _write(os.path.join(args.out, "circuit.json"), result["json"])
        _write(os.path.join(args.out, "circuit.dot"), result["dot"])
    if args.svg:
        _write(args.svg, result["svg"])
    if args.verilog:
        _write(args.verilog, result["verilog"])
    if args.json:
        _write(args.json, result["json"])
    if args.dot:
        _write(args.dot, result["dot"])
    return 0
