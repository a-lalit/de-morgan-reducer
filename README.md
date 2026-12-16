# De Morgan reducer and circuit generator

A Python 3.10+ tool that takes a Boolean equation, applies De Morgan's theorem one step at a time until the expression is in negation normal form, and draws a gate-level circuit of the result. An optional second stage minimizes the expression with the Quine–McCluskey method (Petrick's method, with a greedy fallback).

The package uses only the Python standard library. Graphviz is not required; the SVG schematic is drawn in pure Python. The same picture can be opened in a browser or, when Tk is installed, in the desktop window.

## What you can type

One parser accepts three notations, mixed freely. Single-letter mode is the default: every letter is its own variable, so `AB` means A AND B.

| Notation | Example | Meaning |
| --- | --- | --- |
| ASCII | `!(A&B \| !C)` | NOT, AND (`&`), OR (`\|`) |
| Verilog style | `!(A && B \|\| !C)` | `!`, `&&`, `\|\|`, plus `1'b0` / `1'b1` |
| Overbar style | `(AB + C')'` | juxtaposition for AND, `+` for OR, `'` for NOT |

Prefix NOT may also be written `~` or `¬`. AND may be written `.`, `*`, or a middle dot. These three examples are the same function. After reduction the ASCII form is:

```text
(!A | !B) & C
```

Multi-letter names (`CLK`, `data_in`) need `--mode multi`. In that mode `AB` is one variable; write `A B`, `A&B`, or `A·B` for AND.

Precedence is NOT, then AND, then OR. `(A&B)&C` is one 3-input AND.

## Command line

From the repository root:

```bash
python -m demorgan_tool "!(A&B | !C)"
```

```text
1. R2, NOT over OR: !(A & B) & !!C
2. R1, NOT over AND: (!A | !B) & !!C
3. R3, double negation: (!A | !B) & C

NNF: (!A | !B) & C

Verification: pass: Verification passed (8 rows, 3 steps, circuit checked)
```

Other useful invocations:

```bash
python -m demorgan_tool "(AB + C')'" --style overbar
python -m demorgan_tool "(A&B)|(A&!B)|(!A&B)" --minimize
python -m demorgan_tool "!(A && B || !C)" --out ./out
python -m demorgan_tool "data_in & !clk" --mode multi --svg circuit.svg --verilog circuit.v
```

`--out DIR` writes `circuit.svg`, `circuit.v`, `circuit.json`, and `circuit.dot`. The single-file flags `--svg`, `--verilog`, `--json`, and `--dot` do the same one file at a time. `--module` and `--output-name` rename the Verilog module and the output net (`F` by default; if that name is already a signal the tool uses `F2`, `F3`, …). `--no-verify` skips the truth-table checks. `--nnf-circuit` keeps the pre-minimization circuit when `--minimize` is on.

With no arguments the program opens the GUI. If Tk is not installed it prints a short message and exits with status 2. A parse error prints a caret under the bad character and exits with status 1.

Minimization defaults to 10 variables and refuses more than 12. Above 14 variables, equivalence checks are skipped and the status line says so.

## GUI

```bash
python -m demorgan_tool
```

The window is titled "De Morgan reducer". Type an equation, pick single-letter or multi-letter mode and an output style, optionally tick Minimize, and press Reduce (or Return). The Examples menu loads the worked equations. Tabs show the rewrite steps, Verilog, JSON, and a zoomable schematic. Save SVG, Verilog, JSON, or DOT from the buttons along the bottom. The status bar reports whether the truth table check passed, failed, or was skipped. Parse errors show up in red with the caret view.

## Library

```python
from demorgan_tool import parse, reduce, run

expr = parse("!(A&B | !C)")
nnf, steps = reduce(expr)
result = run("!(A&B | !C)", minimize=True)
```

`result` carries the step list, NNF, optional minimized form, a circuit object, Verilog, JSON, DOT, SVG, and a verification record.

## Browser application

This repository may also contain a separate browser application (the `src/` and `public/` tree). That web app is independent of this package: it is not imported by `demorgan_tool`, and this tool does not need Node or a browser to run.
