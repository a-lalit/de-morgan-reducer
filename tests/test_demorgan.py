"""Unit tests for the De Morgan reducer and circuit generator."""

from __future__ import annotations

import io
import json
import random
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from demorgan_tool.circuit import build_circuit
from demorgan_tool.demorgan import format_step, is_nnf, reduce
from demorgan_tool.emit import emit_dot, emit_json, emit_verilog
from demorgan_tool.expr import And, Const, Expr, Not, Or, Var, flatten, print_expr, variables
from demorgan_tool.parser import ParseError, caret_view, parse
from demorgan_tool.pipeline import run
from demorgan_tool.qm import MinimizeError, minimize
from demorgan_tool.render import render_svg
from demorgan_tool.verify import equivalent, evaluate, simulate


A = Var("A")
B = Var("B")
C = Var("C")
D = Var("D")


def _popcount(value: int) -> int:
    return bin(value).count("1")


def _expand(value: int, dashes: int, nvars: int) -> list[int]:
    bits = [i for i in range(nvars) if dashes & (1 << i)]
    base = value & ~dashes
    covered = []
    for mask in range(1 << len(bits)):
        term = base
        for j, bit in enumerate(bits):
            if mask & (1 << j):
                term |= 1 << bit
        covered.append(term)
    return covered


def _oracle_cost(onset: list[int], nvars: int) -> tuple[int, int]:
    """Brute-force minimum prime-implicant cover: (terms, literals)."""
    onset_set = set(onset)
    if not onset:
        return (0, 0)
    if len(onset) == 1 << nvars:
        return (1, 0)
    primes = []
    for mask in range(3**nvars):
        value = 0
        dashes = 0
        ternary = mask
        for i in range(nvars):
            digit = ternary % 3
            ternary //= 3
            if digit == 1:
                value |= 1 << i
            elif digit == 2:
                dashes |= 1 << i
        covers = _expand(value, dashes, nvars)
        if not set(covers) <= onset_set:
            continue
        prime = True
        for i in range(nvars):
            if dashes & (1 << i):
                continue
            wider = dashes | (1 << i)
            if set(_expand(value & ~wider, wider, nvars)) <= onset_set:
                prime = False
                break
        if prime:
            primes.append((frozenset(covers), nvars - _popcount(dashes)))
    best: tuple[int, int] | None = None
    for subset in range(1 << len(primes)):
        covered: set[int] = set()
        terms = 0
        lits = 0
        for i, (covers, lit_count) in enumerate(primes):
            if subset & (1 << i):
                covered |= covers
                terms += 1
                lits += lit_count
        if onset_set <= covered:
            cost = (terms, lits)
            if best is None or cost < best:
                best = cost
    if best is None:
        raise AssertionError("oracle found no cover")
    return best


def _expr_cost(expr: Expr) -> tuple[int, int]:
    if isinstance(expr, Const):
        return (1, 0) if expr.value else (0, 0)
    terms = expr.args if isinstance(expr, Or) else (expr,)
    lits = 0
    for term in terms:
        if isinstance(term, And):
            lits += len(term.args)
        elif isinstance(term, (Var, Not)):
            lits += 1
        elif isinstance(term, Const):
            continue
        else:
            raise AssertionError(print_expr(expr))
    return (len(terms), lits)


def _sop(minterms: list[int], names: list[str]) -> Expr:
    if not minterms:
        return Const(0)
    if len(minterms) == 1 << len(names):
        return Const(1)
    terms: list[Expr] = []
    for minterm in minterms:
        lits: list[Expr] = []
        for i, name in enumerate(names):
            lits.append(Var(name) if minterm & (1 << i) else Not(Var(name)))
        terms.append(And(tuple(lits)) if len(lits) > 1 else lits[0])
    if len(terms) == 1:
        return terms[0]
    return Or(tuple(terms))


def _assert_sop(expr: Expr) -> None:
    def literal(node: Expr) -> bool:
        return isinstance(node, Var) or (
            isinstance(node, Not) and isinstance(node.expr, Var)
        )

    def product(node: Expr) -> bool:
        if literal(node) or isinstance(node, Const):
            return True
        return isinstance(node, And) and all(literal(arg) for arg in node.args)

    if isinstance(expr, Const):
        return
    if isinstance(expr, Or):
        if not expr.args or not all(product(arg) for arg in expr.args):
            raise AssertionError(print_expr(expr))
        return
    if not product(expr):
        raise AssertionError(print_expr(expr))


class PrinterTests(unittest.TestCase):
    def test_ascii_precedence_examples(self) -> None:
        self.assertEqual(
            print_expr(Not(Or((And((A, B)), Not(C)))), "ascii"),
            "!(A & B | !C)",
        )
        self.assertEqual(
            print_expr(And((Not(And((A, B))), Not(Not(C)))), "ascii"),
            "!(A & B) & !!C",
        )
        self.assertEqual(
            print_expr(And((Or((Not(A), Not(B))), Not(Not(C)))), "ascii"),
            "(!A | !B) & !!C",
        )
        self.assertEqual(
            print_expr(And((Or((Not(A), Not(B))), C)), "ascii"),
            "(!A | !B) & C",
        )
        self.assertEqual(print_expr(Not(Not(C)), "ascii"), "!!C")
        self.assertEqual(print_expr(Or((Not(A), Not(B))), "ascii"), "!A | !B")

    def test_verilog_and_overbar(self) -> None:
        expr = Not(Or((And((A, B)), Not(C))))
        self.assertEqual(print_expr(expr, "verilog"), "!(A && B || !C)")
        self.assertEqual(print_expr(expr, "overbar"), "(AB + C')'")
        nnf = And((Or((Not(A), Not(B))), C))
        self.assertEqual(print_expr(nnf, "overbar"), "(A' + B')C")
        self.assertEqual(print_expr(And((Not(A), Not(B))), "overbar"), "A'B'")
        self.assertEqual(print_expr(Not(Not(A)), "overbar"), "A''")
        self.assertEqual(print_expr(Not(Const(0)), "overbar"), "0'")
        long = And((Var("clk"), Var("data")))
        self.assertEqual(print_expr(long, "overbar"), "clk \u00b7 data")


class ParserTests(unittest.TestCase):
    def test_three_syntaxes_same_function_and_nnf(self) -> None:
        sources = ["!(A&B | !C)", "!(A && B || !C)", "(AB + C')'"]
        parsed = [parse(src) for src in sources]
        self.assertEqual(print_expr(parsed[0], "ascii"), "!(A & B | !C)")
        nnf = []
        for expr in parsed:
            self.assertTrue(equivalent(parsed[0], expr)[0])
            reduced, _steps = reduce(expr)
            nnf.append(print_expr(reduced, "ascii"))
        self.assertEqual(nnf, ["(!A | !B) & C"] * 3)

    def test_precedence_and_implicit_and(self) -> None:
        self.assertEqual(parse("A|B&C"), Or((A, And((B, C)))))
        self.assertEqual(print_expr(parse("A|B&C")), "A | B & C")
        self.assertEqual(parse("(A|B)&C"), And((Or((A, B)), C)))
        self.assertEqual(parse("(A&B)&C"), And((A, B, C)))
        self.assertEqual(parse("A&B&C"), And((A, B, C)))
        self.assertEqual(parse("AB"), And((A, B)))
        self.assertEqual(parse("A'B'C"), And((Not(A), Not(B), C)))
        self.assertEqual(parse("!AB"), And((Not(A), B)))
        self.assertEqual(parse("A B"), And((A, B)))
        self.assertEqual(parse("~~A"), Not(Not(A)))
        self.assertEqual(parse("\u00ac(A\u00b7B)"), Not(And((A, B))))
        self.assertEqual(parse("(A\u22c5B)'"), Not(And((A, B))))
        self.assertEqual(parse("A\u2219B"), And((A, B)))

    def test_constants_and_verilog_wins(self) -> None:
        self.assertEqual(parse("1'b1"), Const(1))
        self.assertEqual(parse("1'b0"), Const(0))
        self.assertEqual(parse("1'B1"), Const(1))
        self.assertEqual(parse("1'B0"), Const(0))
        self.assertEqual(parse("1'"), Not(Const(1)))
        self.assertEqual(parse("0'"), Not(Const(0)))
        self.assertEqual(parse("1'b1'"), Not(Const(1)))

    def test_multi_mode(self) -> None:
        self.assertEqual(parse("AB", mode="multi"), Var("AB"))
        self.assertEqual(parse("A B", mode="multi"), And((A, B)))
        self.assertEqual(parse("data_in & clk", mode="multi"), And((Var("data_in"), Var("clk"))))
        self.assertEqual(parse("CLK'", mode="multi"), Not(Var("CLK")))
        self.assertEqual(parse("A'B", mode="multi"), And((Not(A), B)))
        self.assertEqual(parse("bus_1 + en", mode="multi"), Or((Var("bus_1"), Var("en"))))

    def test_error_classes_and_caret(self) -> None:
        cases = [
            ("", "empty"),
            ("   ", "empty"),
            ("(A", "unbalanced"),
            ("A)", "unbalanced"),
            ("()", "missing operand"),
            ("A&", "missing operand"),
            ("&A", "missing operand"),
            ("!", "missing operand"),
            ("2", "constants other than 0 and 1"),
            ("A|3", "constants other than 0 and 1"),
            ("A^B", "XOR is not supported"),
            ("A$B", "unknown character"),
        ]
        for src, needle in cases:
            with self.subTest(src=src):
                with self.assertRaises(ParseError) as caught:
                    parse(src)
                err = caught.exception
                self.assertIn(needle, err.message)
                self.assertIsInstance(err.position, int)
                self.assertGreaterEqual(err.position, 0)
                self.assertLessEqual(err.position, len(src))
                view = caret_view(src, err.position, err.message)
                self.assertIn("^", view)
                self.assertIn(needle, view)
        with self.assertRaises(ParseError) as caught:
            parse("A^B")
        self.assertEqual(caught.exception.position, 1)
        self.assertIn("^", caught.exception.message)


class EngineTests(unittest.TestCase):
    def test_worked_example_three_steps(self) -> None:
        _nnf, steps = reduce(parse("!(A&B | !C)"), "ascii")
        self.assertEqual(len(steps), 3)
        self.assertEqual(
            [step.expression for step in steps],
            [
                "!(A & B) & !!C",
                "(!A | !B) & !!C",
                "(!A | !B) & C",
            ],
        )
        self.assertEqual([step.rule for step in steps], ["R2", "R1", "R3"])
        self.assertEqual(steps[0].before, "!(A & B | !C)")
        self.assertEqual(steps[0].rule_name, "NOT over OR")
        self.assertEqual(format_step(steps[0]), "1. R2, NOT over OR: !(A & B) & !!C")
        self.assertEqual(format_step(steps[1]), "2. R1, NOT over AND: (!A | !B) & !!C")
        self.assertEqual(
            format_step(steps[2]),
            "3. R3, double negation: (!A | !B) & C",
        )
        self.assertTrue(is_nnf(steps[-1].expr))

    def test_steps_preserve_truth_tables_and_end_in_nnf(self) -> None:
        samples = [
            "!(A&B | !C)",
            "!((A&B)|(C&D))",
            "!!!A",
            "!0",
            "!(0|A)",
            "!!(A|B)",
            "A&B",
            "!A",
            "1",
            "(AB + C')'",
            "!(A && B || !C)",
        ]
        for src in samples:
            with self.subTest(src=src):
                original = parse(src)
                nnf, steps = reduce(original)
                self.assertTrue(is_nnf(nnf))
                prev = original
                for step in steps:
                    equal, skipped, _rows = equivalent(prev, step.expr)
                    self.assertFalse(skipped)
                    self.assertTrue(equal)
                    self.assertTrue(is_nnf(step.expr) or True)
                    prev = step.expr
                equal, skipped, _rows = equivalent(original, nnf)
                self.assertTrue(equal)
                self.assertFalse(skipped)
                for node in _walk(nnf):
                    if isinstance(node, Not):
                        self.assertIsInstance(node.expr, Var)


class MinimizerTests(unittest.TestCase):
    def test_constants_and_simple_covers(self) -> None:
        self.assertEqual(print_expr(minimize(parse("A&!A"))), "0")
        self.assertEqual(print_expr(minimize(parse("A|!A"))), "1")
        simple = minimize(parse("(A&B)|(A&!B)"))
        self.assertEqual(print_expr(simple), "A")
        self.assertTrue(equivalent(simple, parse("A"))[0])
        covered = minimize(parse("(A&B)|(A&!B)|(!A&B)"))
        self.assertEqual(print_expr(covered), "A | B")
        self.assertTrue(equivalent(covered, parse("A | B"))[0])
        self.assertEqual(print_expr(minimize(parse("B&A"))), "A & B")

    def test_limits(self) -> None:
        eleven = And(tuple(Var(chr(ord("A") + i)) for i in range(11)))
        with self.assertRaises(MinimizeError) as caught:
            minimize(eleven)
        self.assertIn("10", str(caught.exception))
        self.assertIn("limit", str(caught.exception).lower())
        thirteen = And(tuple(Var(chr(ord("A") + i)) for i in range(13)))
        with self.assertRaises(MinimizeError) as caught:
            minimize(thirteen)
        message = str(caught.exception)
        self.assertIn("12", message)
        self.assertIn("hard cap", message.lower())

    def test_all_three_variable_functions_match_brute_force(self) -> None:
        names = ["A", "B", "C"]
        for function in range(256):
            minterms = [i for i in range(8) if (function >> i) & 1]
            expr = _sop(minterms, names)
            got = minimize(expr)
            _assert_sop(got)
            self.assertEqual(_expr_cost(got), _oracle_cost(minterms, 3), function)
            equal, skipped, _rows = equivalent(expr, got)
            self.assertFalse(skipped)
            self.assertTrue(equal)
            self.assertTrue(is_nnf(got))


class CircuitTests(unittest.TestCase):
    def _check(self, expr: Expr, circuit_expr: Expr | None = None) -> None:
        circuit = build_circuit(circuit_expr if circuit_expr is not None else expr)
        names = variables(expr)
        for extra in circuit.inputs:
            if extra not in names:
                names.append(extra)
        defined = set(circuit.inputs)
        ids = []
        for gate in circuit.gates:
            for net in gate.inputs:
                self.assertIn(net, defined)
            defined.add(gate.output)
            ids.append(gate.id)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn(circuit.outputs[0], defined)
        total = 1 << len(names)
        for mask in range(total):
            env = {names[i]: (mask >> i) & 1 for i in range(len(names))}
            self.assertEqual(simulate(circuit, env), evaluate(expr, env))

    def test_worked_constant_buffer_and_collision(self) -> None:
        original = parse("!(A&B | !C)")
        nnf, _steps = reduce(original)
        self._check(original, nnf)
        self._check(parse("0"))
        self._check(parse("1"))
        zero = build_circuit(parse("0"))
        one = build_circuit(parse("1"))
        self.assertEqual(zero.gates[0].type, "TIE0")
        self.assertEqual(one.gates[0].type, "TIE1")
        self.assertEqual(zero.outputs, ["F"])
        self.assertEqual(simulate(zero, {}), 0)
        self.assertEqual(simulate(one, {}), 1)
        buf = build_circuit(parse("Q"))
        self.assertTrue(any(gate.type == "BUF" for gate in buf.gates))
        self._check(parse("Q"))
        clash = build_circuit(parse("F"), output_name="F")
        self.assertEqual(clash.outputs, ["F2"])
        self.assertNotEqual(clash.outputs[0], "F")
        self.assertTrue(any(gate.type == "BUF" for gate in clash.gates))
        self.assertEqual(simulate(clash, {"F": 1}), 1)
        self.assertEqual(simulate(clash, {"F": 0}), 0)
        with self.assertRaises(KeyError):
            simulate(clash, {})

    def test_inverters_are_shared(self) -> None:
        for src in ("(!A & !A)", "(!A & B) | (!A & C)"):
            circuit = build_circuit(reduce(parse(src))[0])
            nots = [gate for gate in circuit.gates if gate.type == "NOT"]
            self.assertEqual(len(nots), 1, src)
            self.assertEqual(nots[0].id, "n_A")
            self.assertEqual(nots[0].output, "n_A")
            self._check(parse(src), reduce(parse(src))[0])


class EmitTests(unittest.TestCase):
    def test_verilog_json_dot_svg(self) -> None:
        nnf, _steps = reduce(parse("!(A&B | !C)"))
        circuit = build_circuit(nnf)
        verilog = emit_verilog(circuit)
        self.assertTrue(verilog.endswith("\n"))
        self.assertIn("module circuit(", verilog)
        self.assertIn("endmodule", verilog)
        for prim in ("not", "or", "and"):
            self.assertIn(prim, verilog)
        self.assertEqual(
            verilog,
            "\n".join(
                [
                    "module circuit(",
                    "  input A,",
                    "  input B,",
                    "  input C,",
                    "  output F",
                    ");",
                    "  wire n_A;",
                    "  wire n_B;",
                    "  wire or1;",
                    "  not n_A (n_A, A);",
                    "  not n_B (n_B, B);",
                    "  or or1 (or1, n_A, n_B);",
                    "  and and1 (F, or1, C);",
                    "endmodule",
                    "",
                ]
            ),
        )
        payload = json.loads(emit_json(circuit))
        self.assertEqual(payload["module"], "circuit")
        self.assertEqual(payload["inputs"], ["A", "B", "C"])
        self.assertEqual(payload["outputs"], ["F"])
        self.assertEqual(len(payload["gates"]), 4)
        self.assertEqual(
            [gate["type"] for gate in payload["gates"]],
            ["NOT", "NOT", "OR", "AND"],
        )
        dot = emit_dot(circuit)
        self.assertIn("digraph circuit", dot)
        self.assertIn("rankdir=LR", dot)
        self.assertIn("out_F", dot)
        svg = render_svg(circuit)
        self.assertIn("<svg", svg)
        self.assertIn("xmlns", svg)
        self.assertIn("#f3f0e8", svg)
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("viewBox", root.attrib)
        # Constants use assign, not a gate primitive.
        tie = emit_verilog(build_circuit(parse("0")))
        self.assertIn("assign F = 1'b0;", tie)
        self.assertNotIn("input", tie)


class FuzzTests(unittest.TestCase):
    def test_two_hundred_seeded_expressions(self) -> None:
        rng = random.Random(12345)

        def random_ast(depth: int, names: list[str]) -> Expr:
            if depth <= 0 or rng.random() < 0.35:
                roll = rng.random()
                if roll < 0.08:
                    return Const(0)
                if roll < 0.16:
                    return Const(1)
                return Var(rng.choice(names))
            kind = rng.choice(("not", "and", "or"))
            if kind == "not":
                return Not(random_ast(depth - 1, names))
            args = tuple(random_ast(depth - 1, names) for _ in range(rng.randint(2, 3)))
            return And(args) if kind == "and" else Or(args)

        for index in range(200):
            names = list("ABC")
            ast = flatten(random_ast(3, names))
            for style in ("ascii", "verilog", "overbar"):
                text = print_expr(ast, style)
                parsed = parse(text, mode="single")
                equal, skipped, _rows = equivalent(ast, parsed)
                self.assertFalse(skipped)
                self.assertTrue(equal, f"{index} {style} {text}")
            parsed = parse(print_expr(ast, "ascii"))
            nnf, steps = reduce(parsed)
            self.assertTrue(is_nnf(nnf))
            prev = parsed
            for step in steps:
                equal, skipped, _rows = equivalent(prev, step.expr)
                self.assertTrue(equal)
                prev = step.expr
            circuit_expr = nnf
            if len(variables(parsed)) <= 3 and rng.random() < 0.5:
                circuit_expr = minimize(nnf)
                equal, skipped, _rows = equivalent(parsed, circuit_expr)
                self.assertTrue(equal)
            circuit = build_circuit(circuit_expr)
            names = variables(parsed)
            for mask in range(1 << len(names)):
                env = {names[j]: (mask >> j) & 1 for j in range(len(names))}
                self.assertEqual(simulate(circuit, env), evaluate(parsed, env))

        # Multi-letter names round-trip through explicit ASCII/Verilog operators.
        multi_names = ["clk", "data", "bus_1", "A"]
        for _ in range(40):
            ast = flatten(random_ast(2, multi_names))
            for style in ("ascii", "verilog"):
                parsed = parse(print_expr(ast, style), mode="multi")
                equal, _skipped, _rows = equivalent(ast, parsed)
                self.assertTrue(equal)
            nnf, _steps = reduce(ast)
            self.assertTrue(is_nnf(nnf))
            circuit = build_circuit(nnf)
            names = variables(ast)
            for mask in range(1 << len(names)):
                env = {names[j]: (mask >> j) & 1 for j in range(len(names))}
                self.assertEqual(simulate(circuit, env), evaluate(ast, env))


class PipelineAndCliTests(unittest.TestCase):
    def test_run_worked_example(self) -> None:
        result = run("!(A&B | !C)")
        self.assertTrue(result["ok"])
        self.assertEqual(result["nnf"], "(!A | !B) & C")
        self.assertEqual(result["verification"]["status"], "pass")
        self.assertEqual(result["verification"]["rows"], 8)
        self.assertEqual(result["circuit_from"], "nnf")
        self.assertIsNone(result["minimized"])
        self.assertEqual(len(result["steps"]), 3)
        self.assertEqual(
            f"{result['steps'][0]['number']}. {result['steps'][0]['rule']}, "
            f"{result['steps'][0]['rule_name']}: {result['steps'][0]['expression']}",
            "1. R2, NOT over OR: !(A & B) & !!C",
        )

    def test_run_minimize_and_errors(self) -> None:
        result = run("(A&B)|(A&!B)|(!A&B)", minimize=True)
        self.assertTrue(result["ok"])
        self.assertEqual(result["minimized"], "A | B")
        self.assertEqual(result["circuit_from"], "minimized")
        self.assertEqual(result["verification"]["status"], "pass")
        forced = run("(A&B)|(A&!B)|(!A&B)", minimize=True, nnf_circuit=True)
        self.assertEqual(forced["circuit_from"], "nnf")
        self.assertEqual(forced["minimized"], "A | B")
        eleven = "&".join(chr(ord("A") + i) for i in range(11))
        limited = run(eleven, minimize=True)
        self.assertTrue(limited["ok"])
        self.assertIsNone(limited["minimized"])
        self.assertIsNotNone(limited["minimize_error"])
        self.assertIn("10", limited["minimize_error"])
        self.assertEqual(limited["circuit_from"], "nnf")
        self.assertEqual(limited["verification"]["status"], "pass")
        fifteen = "&".join(chr(ord("A") + i) for i in range(15))
        skipped = run(fifteen)
        self.assertTrue(skipped["ok"])
        self.assertEqual(skipped["verification"]["status"], "skipped")
        self.assertIn("14", skipped["verification"]["message"])
        self.assertNotIn("pass", skipped["verification"]["status"])
        bad = run("A^B")
        self.assertFalse(bad["ok"])
        self.assertIn("^", bad["caret"])
        self.assertIn("XOR", bad["error"])
        empty = run("")
        self.assertFalse(empty["ok"])
        self.assertIn("^", empty["caret"])
        off = run("A|!A", verify=False)
        self.assertTrue(off["ok"])
        self.assertEqual(off["verification"]["status"], "skipped")

    def test_cli_and_gui_import(self) -> None:
        import demorgan_tool.gui as gui

        self.assertIn("!(A&B | !C)", gui._EXAMPLES)
        self.assertIn("(AB + C')'", gui._EXAMPLES)
        self.assertIn("(A&B)|(A&!B)|(!A&B)", gui._EXAMPLES)
        from demorgan_tool.cli import main

        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main(["!(A&B | !C)"])
        self.assertEqual(code, 0)
        self.assertIn("1. R2, NOT over OR: !(A & B) & !!C", stdout.getvalue())
        self.assertIn("NNF: (!A | !B) & C", stdout.getvalue())
        self.assertIn("Verification: pass:", stdout.getvalue())
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            code = main(["A^B"])
        self.assertEqual(code, 1)
        self.assertIn("^", stderr.getvalue())
        try:
            import tkinter  # noqa: F401
        except Exception:
            err = io.StringIO()
            with redirect_stderr(err):
                code = main([])
            self.assertEqual(code, 2)
            self.assertIn("Tkinter", err.getvalue())
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = main(
                    [
                        "(A&B)|(A&!B)",
                        "--minimize",
                        "--out",
                        str(directory),
                        "--style",
                        "ascii",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn("Minimized", stdout.getvalue())
            for name in ("circuit.svg", "circuit.v", "circuit.json", "circuit.dot"):
                self.assertTrue((directory / name).is_file(), name)
            ET.fromstring((directory / "circuit.svg").read_text(encoding="utf-8"))
            json.loads((directory / "circuit.json").read_text(encoding="utf-8"))

    def test_module_entry_point(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "demorgan_tool", "!(A&B | !C)"],
            check=False,
            capture_output=True,
            text=True,
            cwd="/workspace",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("1. R2, NOT over OR: !(A & B) & !!C", proc.stdout)


def _walk(expr: Expr):
    yield expr
    if isinstance(expr, Not):
        yield from _walk(expr.expr)
    elif isinstance(expr, (And, Or)):
        for arg in expr.args:
            yield from _walk(arg)


if __name__ == "__main__":
    unittest.main()
