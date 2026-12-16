# PRD: De Morgan Reducer and Circuit Generator

Status: Draft v1.0 | Date: 1 December 2026 | Language: Python 3.10+ | Dependencies: none (standard library only)

## 1. Summary

A tool that takes a Boolean equation, applies De Morgan's theorem one step at a time until no De Morgan rule can be applied, prints every step, and then generates a gate-level circuit from the final form. An optional second stage minimizes the expression with the Quine-McCluskey method. The tool ships as a command-line program and as a small Tkinter GUI for people who do not want a terminal.

## 2. Goals and non-goals

### Goals

- G1: Accept ASCII, Verilog-style and overbar-style equations in one parser.
- G2: Show each De Morgan step with the rule name and the exact sub-expression that changed.
- G3: Stop at negation normal form (NNF): NOT appears only directly on single variables.
- G4: Offer Quine-McCluskey minimization as a separate, clearly labeled optional stage.
- G5: Generate a circuit with multi-input gates and export SVG, Graphviz DOT, gate-level Verilog and a JSON netlist.
- G6: Prove correctness automatically: every step, the minimizer result and the final circuit are checked against the original truth table.
- G7: Run on the Python standard library only. Graphviz is optional.

### Non-goals for v1

- XOR, XNOR, NAND and NOR operators in the input (planned for v2).
- Sequential logic, multiple outputs, technology mapping, timing analysis.

## 3. Users and use cases

- A student learning De Morgan's theorem who wants to see every rewrite.
- A digital or VLSI designer who wants a quick structural netlist.
- A non-CLI user who opens the GUI, types an equation, clicks Reduce and saves the picture.

## 4. Functional requirements

### 4.1 Input language

One parser accepts all of these, mixed freely:

- NOT, prefix: `!`, `~`, or the Unicode NOT sign.
- NOT, postfix (overbar style): `'` after a variable or a closing bracket.
- AND: `&`, `&&`, `.`, `*`, the middle dot, or implicit AND (two factors written next to each other).
- OR: `||`, `|` or `+`.
- Brackets: `(` and `)`.
- Constants: `0` and `1`, also Verilog style `1'b0` and `1'b1`.

Precedence from high to low: NOT, AND, OR. AND and OR are associative, so `(A&B)&C` is read as one 3-input AND.

Variable modes:

- **Single-letter mode (default).** Every letter is its own variable, so `AB` means A AND B and `A'B'C` means A' AND B' AND C. Names are case-sensitive.
- **Multi-letter mode** (`--mode multi`). A name is a run of letters, digits and underscore, such as `CLK` or `data_in`. AND must then be explicit (`&`, `.`, `*`) or written with a space or bracket, so `AB` is one variable.

These three inputs mean the same function:

- ASCII: `!(A&B | !C)`
- Verilog style: `!(A && B || !C)`
- Overbar style: `(AB + C')'`

Errors raise a ParseError that carries the character position. The CLI and GUI show the input with a caret under the problem. Cases covered: unknown character, unbalanced bracket, missing operand, empty input, constants other than 0 and 1.

### 4.2 De Morgan engine

Rules, applied to a NOT node:

- R1, NOT over AND: `!(x1 & x2 & ... & xn)` becomes `!x1 | !x2 | ... | !xn`.
- R2, NOT over OR: `!(x1 | x2 | ... | xn)` becomes `!x1 & !x2 & ... & !xn`.
- R3, double negation: `!!x` becomes `x`.
- R4, constants: `!0` becomes `1` and `!1` becomes `0`.

Strategy:

- Each step finds the outermost, leftmost NOT node where a rule applies and rewrites only that node.
- Repeat until no rule applies. Termination is guaranteed because each rewrite moves a NOT closer to the leaves or removes it.
- The engine performs no other simplification (no A+0, A.A, absorption). That belongs to the optional minimizer.
- Nested ANDs inside an AND (and ORs inside an OR) are merged after each rewrite. This is associativity and is not counted as a step.

Each step record holds: step number, rule name, sub-expression before, sub-expression after, full expression after.

Worked example, input `!(A&B | !C)`:

1. R2, NOT over OR: `!(A & B) & !!C`
2. R1, NOT over AND: `(!A | !B) & !!C`
3. R3, double negation: `(!A | !B) & C`

Final form: no rule applies, so the process stops.

### 4.3 Optional minimization (Quine-McCluskey)

- Enabled with `--minimize` or a GUI checkbox. Runs after De Morgan and is shown as its own stage.
- Steps: list minterms, generate prime implicants, find essential primes, cover the rest with Petrick's method (greedy fallback if the search grows too large).
- Result is a minimal sum of products. Ties are broken by fewer terms, then fewer literals.
- Limit: 10 variables by default, hard cap 12, with a clear message above that.
- Edge cases: constant 0 and constant 1 functions return a constant.
- When enabled, the circuit is built from the minimized expression. A flag can force the NNF circuit instead.

### 4.4 Circuit generation

- Gate set: AND and OR with any number of inputs (2 or more), NOT, BUF, TIE0 and TIE1 for constants.
- Each variable is one input net. Each inverted variable gets one shared inverter named `n_<var>`.
- Identical sub-expressions share one gate.
- The top gate drives the output net `F`. If F is already a variable, the next free name is used. A BUF drives the output when the result is just a variable.
- Gates are listed in topological order.

### 4.5 Outputs

- **SVG.** Own pure-Python renderer, so Graphviz is not needed. Left-to-right layered layout, standard symbols (D-shape AND, curved OR, triangle with bubble for NOT), right-angle wires, junction dots, long wires routed through reserved tracks so they do not cross gates.
- **DOT.** Graphviz source for people who prefer that toolchain.
- **Verilog.** Structural gate-level module using the `and`, `or`, `not` and `buf` primitives, which accept any number of inputs. Constants use `assign`.
- **JSON.** Fields: `module`, `expression`, `inputs`, `outputs`, `gates` (each with `id`, `type`, `inputs`, `output`).

### 4.6 Verification

- After every De Morgan step, the truth table of the new expression must equal the previous one.
- The minimizer result must equal the original.
- The circuit is simulated gate by gate and compared with the original equation.
- Exhaustive checks run up to 14 variables. Above that, checks are skipped with a visible notice, never silently.
- A failed check is an internal error and stops the run.

### 4.7 Command line

- `python -m demorgan_tool "EXPR"` prints the steps.
- `--mode single|multi`, `--style ascii|verilog|overbar` (how expressions are printed), `--minimize`.
- `--out DIR` writes `circuit.svg`, `circuit.v`, `circuit.json` and `circuit.dot`. Single-file flags `--svg`, `--verilog`, `--json`, `--dot` are also available.
- `--module NAME`, `--output-name NAME`, `--no-verify`.
- Running with no arguments opens the GUI.

### 4.8 GUI (Tkinter, standard library)

- Input box, syntax-mode selector, output-style selector, Minimize checkbox, Reduce button (Enter key also works), Examples menu.
- Tabs: Steps, Verilog, JSON, Circuit.
- Circuit tab draws the schematic on a scrollable canvas with zoom in and out.
- Save buttons for SVG, Verilog, JSON and DOT.
- Status line shows the verification result. Parse errors appear in red with the caret view.
- No installation step. Works on Windows, Linux and macOS wherever Tkinter is present.

## 5. Non-functional requirements

- Typical expressions (up to 8 variables) finish in under 100 ms, excluding file writes.
- Output is deterministic: the same input always produces the same text and the same SVG.
- The core (parser, engine, circuit) never imports Tkinter, so it is usable as a library and testable headless.
- Type hints throughout and a unit test suite using only `unittest`.

## 6. Architecture

Data flow: text, then lexer and parser, then AST, then De Morgan engine, then optional minimizer, then circuit builder, then emitters (SVG, DOT, Verilog, JSON). The verifier runs alongside.

- `expr.py`: AST node types, printers for the three styles.
- `parser.py`: lexer, recursive-descent parser, ParseError.
- `demorgan.py`: rewrite engine and step records.
- `qm.py`: Quine-McCluskey and Petrick's method.
- `verify.py`: truth tables, equivalence, circuit simulation.
- `circuit.py`: gate graph builder.
- `emit.py`: Verilog, JSON and DOT writers.
- `render.py`: layout and drawing primitives, SVG writer.
- `pipeline.py`: one `run()` function shared by CLI and GUI.
- `cli.py` and `gui.py`: front ends.

The renderer produces a neutral list of drawing primitives (polylines, circles, text). The SVG writer and the Tkinter canvas both consume the same list, so the GUI picture and the saved SVG are identical.

## 7. Test plan

- Parser: all three syntaxes give the same AST for equivalent inputs; precedence; implicit AND; both variable modes; each error case.
- Engine: result is always NNF; every step preserves the truth table; known worked examples match exactly.
- Minimizer: compared against a brute-force minimal cover on small random functions; constants.
- Circuit: simulation equals the expression on random expressions; sharing of inverters; output-name collision; BUF and TIE cases.
- Emitters: Verilog text structure and JSON schema checks; SVG is well-formed XML.
- Random fuzzing: a few thousand generated expressions through the whole pipeline.

## 8. Milestones

- M1: AST, printers, lexer and parser with tests.
- M2: De Morgan engine with step log and verifier.
- M3: Circuit builder and Verilog, JSON and DOT writers.
- M4: SVG renderer.
- M5: Quine-McCluskey minimizer.
- M6: CLI and pipeline.
- M7: Tkinter GUI, README, packaging.

## 9. Decisions and risks

- Decision: single-letter mode is the default, so `AB` means A AND B. Multi-letter mode is opt-in.
- Decision: De Morgan stage does only De Morgan. Minimization is separate and optional.
- Decision: multi-input gates, not forced 2-input trees.
- Risk: the Verilog-style constant `1'b1` clashes with `1'` followed by `b1` in overbar style. The Verilog reading wins.
- Risk: Quine-McCluskey grows exponentially, hence the variable cap.
- Risk: automatic layout can produce crossings on large circuits. Mitigation: ordering by neighbor averages and reserved wire tracks.
- Risk: Tkinter is missing on some minimal Linux installs. Mitigation: the CLI works without it and prints a clear message.

## 10. Acceptance criteria

- The worked example in section 4.2 produces exactly the three steps shown.
- All three input syntaxes give identical results.
- Every generated circuit passes the simulation check.
- Verilog output compiles in an open-source simulator, and the SVG opens in a browser.
- A non-CLI user can complete the full flow in the GUI without reading documentation.

## 11. Future work (v2)

- XOR, XNOR, NAND, NOR in the input, and NAND-only or NOR-only mapping.
- Multiple outputs and truth-table input.
- Self-checking Verilog testbench generation.
- Single-file executable build.
