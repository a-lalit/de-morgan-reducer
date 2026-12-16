import assert from "node:assert/strict";
import { test } from "node:test";

import { buildCircuit, simulate } from "./circuit.ts";
import { reduceDemorgan } from "./demorgan.ts";
import { emitJson, emitVerilog } from "./emit.ts";
import { evaluate, isNnf, printAscii, type Expr } from "./expr.ts";
import { ParseError, caretView, parse } from "./parser.ts";
import { run } from "./pipeline.ts";
import { listPrimes, minimize } from "./qm.ts";
import { renderSvg } from "./render.ts";
import { equivalent } from "./verify.ts";

test("worked example prints the three De Morgan steps", () => {
  const parsed = parse("!(A&B | !C)");
  assert.equal(printAscii(parsed), "!(A & B | !C)");
  const { expr, steps } = reduceDemorgan(parsed, "ascii");
  assert.deepEqual(
    steps.map((s) => `${s.number}. ${s.rule}, ${s.ruleName}: ${s.expression}`),
    [
      "1. R2, NOT over OR: !(A & B) & !!C",
      "2. R1, NOT over AND: (!A | !B) & !!C",
      "3. R3, double negation: (!A | !B) & C",
    ],
  );
  assert.equal(steps[0]!.before, "!(A & B | !C)");
  assert.equal(printAscii(expr), "(!A | !B) & C");
  assert.equal(isNnf(expr), true);
});

test("three syntaxes are the same function", () => {
  const forms = ["!(A&B | !C)", "!(A && B || !C)", "(AB + C')'"];
  const reduced = forms.map((src) => reduceDemorgan(parse(src)).expr);
  for (const expr of reduced) assert.equal(printAscii(expr), "(!A | !B) & C");
  assert.equal(equivalent(parse(forms[0]!), parse(forms[1]!)).equal, true);
  assert.equal(equivalent(parse(forms[0]!), parse(forms[2]!)).equal, true);
});

test("precedence, implicit AND, and both variable modes", () => {
  assert.equal(printAscii(parse("A+B C")), "A | B & C");
  assert.equal(equivalent(parse("A+B C"), parse("A | (B & C)")).equal, true);
  assert.equal(printAscii(parse("A(B+C)")), "A & (B | C)");
  assert.equal(printAscii(parse("AB+C")), "A & B | C");
  assert.equal(printAscii(parse("A'B'C")), "!A & !B & C");
  assert.equal(printAscii(parse("(A&B)&C")), "A & B & C");
  assert.equal(printAscii(parse("AB", "multi")), "AB");
  assert.equal(printAscii(parse("A B", "multi")), "A & B");
  assert.equal(printAscii(parse("data_in & CLK'", "multi")), "data_in & !CLK");
  assert.equal(printAscii(parse("1'b1")), "1");
  assert.equal(printAscii(parse("1'b0")), "0");
  assert.equal(printAscii(parse("1'")), "!1");
});

test("parse errors carry a caret", () => {
  const cases: [string, string][] = [
    ["", "empty input"],
    ["   ", "empty input"],
    ["(A", "unbalanced bracket"],
    ["A)", "unbalanced bracket"],
    ["A&", "missing operand"],
    ["&A", "missing operand"],
    ["A$B", "unknown character"],
    ["A^B", "XOR"],
    ["2", "constants other than 0 and 1"],
  ];
  for (const [src, snippet] of cases) {
    assert.throws(
      () => parse(src),
      (err: unknown) => {
        assert.ok(err instanceof ParseError);
        assert.match(err.message, new RegExp(snippet));
        assert.match(caretView(src, err.position, err.message), /\^/);
        return true;
      },
    );
  }
});

test("engine stays in NNF and preserves the truth table", () => {
  const samples = ["!((A&B)|(C&D))", "!!!A", "!0", "!(0|A)", "!!(A|B)", "!(A|B|C)", "(AB + C')'", "¬(A·B)"];
  for (const src of samples) {
    const parsed = parse(src);
    const { expr, steps } = reduceDemorgan(parsed);
    assert.equal(isNnf(expr), true, src);
    let prev = parsed;
    for (const step of steps) {
      assert.equal(equivalent(prev, step.expr).equal, true, src);
      prev = step.expr;
    }
    assert.equal(printAscii(reduceDemorgan(parse("!!!A")).expr), "!A");
    assert.equal(printAscii(reduceDemorgan(parse("!0")).expr), "1");
  }
});

test("minimizer constants, absorption-like covers, and caps", () => {
  assert.equal(printAscii(minimize(parse("A&!A"))), "0");
  assert.equal(printAscii(minimize(parse("A|!A"))), "1");
  assert.equal(printAscii(minimize(parse("(A&B)|(A&!B)"))), "A");
  const cover = minimize(parse("(A&B)|(A&!B)|(!A&B)"));
  assert.equal(equivalent(cover, parse("A|B")).equal, true);
  assert.equal(printAscii(cover), "A | B");
  assert.throws(() => minimize(parse("ABCDEFGHIJK")), /limit is 10/);
  assert.throws(() => minimize(parse("ABCDEFGHIJKLM"), 12), /hard cap is 12/);
});

function termCost(e: Expr): { terms: number; lits: number } {
  if (e.t === "const") return { terms: 0, lits: 0 };
  const terms = e.t === "or" ? [...e.args] : [e];
  let lits = 0;
  for (const term of terms) {
    if (term.t === "and") lits += term.args.length;
    else if (term.t === "var" || term.t === "not") lits += 1;
    else if (term.t === "const") lits += 0;
    else lits += 1;
  }
  return { terms: terms.length, lits };
}

test("minimizer matches brute-force prime covers on 3 variables", () => {
  const vars = ["A", "B", "C"];
  for (let mask = 0; mask < 256; mask += 1) {
    const products: Expr[] = [];
    for (let i = 0; i < 8; i += 1) {
      if ((mask & (1 << i)) === 0) continue;
      const lits: Expr[] = [];
      for (let b = 0; b < 3; b += 1) {
        const variable: Expr = { t: "var", name: vars[b]! };
        lits.push((i >> b) & 1 ? variable : { t: "not", expr: variable });
      }
      products.push({ t: "and", args: lits });
    }
    const expr: Expr = products.length === 0 ? { t: "const", value: 0 } : products.length === 1 ? products[0]! : { t: "or", args: products };
    const got = minimize(expr, 12);
    assert.equal(equivalent(expr, got).equal, true, `mask ${mask}`);
    if (got.t === "const") continue;
    const detail = listPrimes(expr);
    assert.ok(detail.primes.length <= 20);
    let bestT = Infinity;
    let bestL = Infinity;
    const p = detail.primes.length;
    for (let bits = 1; bits < 2 ** p; bits += 1) {
      const covered = new Set<number>();
      let terms = 0;
      let lits = 0;
      for (let i = 0; i < p; i += 1) {
        if ((bits & (1 << i)) === 0) continue;
        terms += 1;
        lits += detail.primes[i]!.lits;
        for (const m of detail.primes[i]!.covers) covered.add(m);
      }
      if (detail.minterms.some((m) => !covered.has(m))) continue;
      if (terms < bestT || (terms === bestT && lits < bestL)) {
        bestT = terms;
        bestL = lits;
      }
    }
    const cost = termCost(got);
    assert.equal(cost.terms, bestT, `terms mask ${mask} got ${printAscii(got)}`);
    assert.equal(cost.lits, bestL, `lits mask ${mask} got ${printAscii(got)}`);
  }
});

test("circuit simulation, shared inverter, buffer, and name collision", () => {
  const worked = run("!(A&B | !C)");
  assert.equal(worked.ok, true);
  if (!worked.ok) return;
  assert.equal(worked.verification.status, "pass");
  assert.match(worked.verilog, /module circuit\(/);
  assert.match(worked.verilog, /endmodule/);
  assert.match(worked.verilog, /not n_A/);
  assert.match(worked.verilog, /not n_B/);
  const parsed = JSON.parse(worked.jsonText) as { gates: { type: string }[]; outputs: string[] };
  assert.ok(parsed.gates.length >= 1);
  assert.deepEqual(parsed.outputs, ["F"]);
  assert.match(worked.svg, /<svg/);
  assert.match(worked.svg, /<\/svg>/);

  const shared = buildCircuit(parse("(!A & B) | (!A & C)"));
  assert.equal(shared.gates.filter((g) => g.type === "NOT").length, 1);
  assert.equal(shared.gates.some((g) => g.id === "n_A"), true);

  const buf = buildCircuit(parse("A"));
  assert.equal(buf.gates.length, 1);
  assert.equal(buf.gates[0]!.type, "BUF");
  assert.deepEqual(buf.outputs, ["F"]);

  const clash = buildCircuit(parse("F"));
  assert.equal(clash.gates[0]!.type, "BUF");
  assert.notEqual(clash.outputs[0], "F");
  assert.equal(clash.outputs[0], "F2");

  const tie = buildCircuit(parse("1'b0"));
  assert.equal(tie.gates[0]!.type, "TIE0");
  assert.equal(simulate(tie, {}), 0);
  assert.match(emitVerilog(tie), /assign F = 1'b0;/);
  const json = JSON.parse(emitJson(tie)) as { module: string };
  assert.equal(json.module, "circuit");
});

test("fuzz the pipeline", () => {
  let seed = 0x51ed;
  const rnd = () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  const leaf = (): Expr => {
    if (rnd() < 0.08) return { t: "const", value: rnd() < 0.5 ? 0 : 1 };
    const names = ["A", "B", "C", "D"];
    return { t: "var", name: names[Math.floor(rnd() * names.length)]! };
  };
  const gen = (depth: number): Expr => {
    if (depth <= 0 || rnd() < 0.35) return leaf();
    const k = rnd();
    if (k < 0.3) return { t: "not", expr: gen(depth - 1) };
    const n = 2 + Math.floor(rnd() * 2);
    const args = Array.from({ length: n }, () => gen(depth - 1));
    return k < 0.65 ? { t: "and", args } : { t: "or", args };
  };
  for (let i = 0; i < 200; i += 1) {
    const expr = gen(3);
    const src = printAscii(expr);
    const again = parse(src);
    assert.equal(equivalent(expr, again).equal, true, src);
    const minimized = i % 2 === 0;
    const result = run(src, { minimize: minimized });
    assert.equal(result.ok, true, result.ok ? "" : result.error);
    if (!result.ok) continue;
    assert.equal(result.verification.status, "pass", src);
    if (result.minimized) {
      assert.equal(equivalent(parse(src), parse(result.minimized)).equal, true);
    }
    const rows = 2 ** new Set(result.variables).size;
    for (let r = 0; r < rows; r += 1) {
      const env: Record<string, 0 | 1> = {};
      result.variables.forEach((name, b) => {
        env[name] = ((r >> b) & 1) as 0 | 1;
      });
      assert.equal(simulate(result.circuit, env), evaluate(parse(src), env));
    }
    assert.equal(isNnf(reduceDemorgan(parse(src)).expr), true);
  }
});

test("render is deterministic", () => {
  const a = renderSvg(buildCircuit(parse("!(A&B | !C)")));
  const b = renderSvg(buildCircuit(parse("!(A&B | !C)")));
  assert.equal(a, b);
  assert.match(a, /viewBox=/);
});
