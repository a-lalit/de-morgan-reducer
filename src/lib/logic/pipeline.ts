// One run: parse, reduce, optionally minimize, build the circuit, verify, and render.
import { buildCircuit, type Circuit } from "./circuit.ts";
import { reduceDemorgan, type Step } from "./demorgan.ts";
import { emitDot, emitJson, emitVerilog } from "./emit.ts";
import { evaluate, printExpr, variables, type Expr, type Style, type VarMode } from "./expr.ts";
import { ParseError, caretView, parse } from "./parser.ts";
import { MinimizeError, minimize } from "./qm.ts";
import { renderSvg } from "./render.ts";
import { circuitMatches, equivalent } from "./verify.ts";

export type RunOptions = {
  mode?: VarMode;
  style?: Style;
  minimize?: boolean;
  maxVars?: number;
  moduleName?: string;
  outputName?: string;
  verify?: boolean;
  /** When minimizing, build the schematic from NNF instead of the cover. */
  nnfCircuit?: boolean;
};

export type Verification = {
  status: "pass" | "skipped" | "fail";
  message: string;
  rows: number;
  stepsChecked: number;
  circuitChecked: boolean;
  minimizedChecked: boolean;
};

export type RunOk = {
  ok: true;
  input: string;
  parsed: string;
  steps: Step[];
  nnf: string;
  minimized: string | null;
  minimizeError: string | null;
  circuitFrom: "nnf" | "minimized";
  circuit: Circuit;
  verilog: string;
  jsonText: string;
  dot: string;
  svg: string;
  verification: Verification;
  variables: string[];
  table: { headers: string[]; rows: number[][] } | null;
};

export type RunFail = {
  ok: false;
  error: string;
  caret: string;
  position: number;
};

export type RunResult = RunOk | RunFail;

function internal(message: string): RunFail {
  return { ok: false, error: message, caret: message, position: 0 };
}

function truthTable(original: Expr, minimized: Expr | null): RunOk["table"] {
  const vars = variables(original);
  if (vars.length > 6) return null;
  const headers = [...vars, "F"];
  if (minimized) headers.push("min");
  const rows: number[][] = [];
  const n = vars.length;
  const total = 2 ** n;
  for (let i = 0; i < total; i += 1) {
    const env: Record<string, 0 | 1> = {};
    const bits: number[] = [];
    for (let b = 0; b < n; b += 1) {
      const bit = ((i >> (n - 1 - b)) & 1) as 0 | 1;
      env[vars[b]!] = bit;
      bits.push(bit);
    }
    const row = [...bits, evaluate(original, env)];
    if (minimized) row.push(evaluate(minimized, env));
    rows.push(row);
  }
  return { headers, rows };
}

export function run(input: string, options: RunOptions = {}): RunResult {
  const mode = options.mode ?? "single";
  const style = options.style ?? "ascii";
  const doMin = options.minimize ?? false;
  const maxVars = options.maxVars ?? 10;
  const moduleName = options.moduleName ?? "circuit";
  const outputName = options.outputName ?? "F";
  const verify = options.verify !== false;
  const nnfCircuit = options.nnfCircuit ?? false;

  let parsed: Expr;
  try {
    parsed = parse(input, mode);
  } catch (err) {
    if (err instanceof ParseError) {
      return { ok: false, error: err.message, caret: caretView(input, err.position, err.message), position: err.position };
    }
    throw err;
  }

  let reduced: { expr: Expr; steps: Step[] };
  try {
    reduced = reduceDemorgan(parsed, style);
  } catch (err) {
    return internal(err instanceof Error ? err.message : "Internal error: De Morgan failed");
  }

  let skipped = false;
  let rows = 0;
  let stepsChecked = 0;
  if (verify) {
    let prev = parsed;
    for (const step of reduced.steps) {
      const eq = equivalent(prev, step.expr);
      if (eq.skipped) {
        skipped = true;
        break;
      }
      stepsChecked += 1;
      rows = eq.rows;
      if (!eq.equal) return internal(`Internal error: step ${step.number} changed the truth table`);
      prev = step.expr;
    }
    if (!skipped && reduced.steps.length === 0) {
      const eq = equivalent(parsed, reduced.expr);
      skipped = eq.skipped;
      rows = eq.rows;
    }
  }

  let minimizedExpr: Expr | null = null;
  let minimizeError: string | null = null;
  if (doMin) {
    try {
      minimizedExpr = minimize(reduced.expr, maxVars);
      if (verify && !skipped) {
        const eq = equivalent(parsed, minimizedExpr);
        if (eq.skipped) skipped = true;
        else if (!eq.equal) return internal("Internal error: minimizer result does not match the original");
      }
    } catch (err) {
      if (err instanceof MinimizeError) minimizeError = err.message;
      else return internal(err instanceof Error ? err.message : "Internal error: minimizer failed");
    }
  }

  const circuitFrom: "nnf" | "minimized" = doMin && minimizedExpr && !nnfCircuit ? "minimized" : "nnf";
  const sourceExpr = circuitFrom === "minimized" && minimizedExpr ? minimizedExpr : reduced.expr;

  let circuit: Circuit;
  try {
    circuit = buildCircuit(sourceExpr, { module: moduleName, outputName, style });
  } catch (err) {
    const message = err instanceof Error ? err.message : "could not build circuit";
    return { ok: false, error: message, caret: message, position: 0 };
  }

  let circuitChecked = false;
  if (verify && !skipped) {
    const eq = circuitMatches(parsed, circuit);
    if (eq.skipped) skipped = true;
    else if (!eq.equal) return internal("Internal error: circuit does not match the original equation");
    else {
      circuitChecked = true;
      rows = eq.rows;
    }
  }

  const varCount = new Set([...variables(parsed), ...circuit.inputs]).size;
  let verification: Verification;
  if (!verify) {
    verification = {
      status: "skipped",
      message: "Verification was turned off.",
      rows: 0,
      stepsChecked: 0,
      circuitChecked: false,
      minimizedChecked: false,
    };
  } else if (skipped || varCount > 14) {
    verification = {
      status: "skipped",
      message: `Checks skipped: ${varCount} variables exceeds the exhaustive limit of 14. The result was not proved.`,
      rows: 0,
      stepsChecked,
      circuitChecked: false,
      minimizedChecked: false,
    };
  } else {
    const bits = [
      stepsChecked ? `${stepsChecked} De Morgan step${stepsChecked === 1 ? "" : "s"}` : "no rewrite steps",
      minimizedExpr ? "minimizer" : null,
      "gate simulation",
    ]
      .filter(Boolean)
      .join(", ");
    verification = {
      status: "pass",
      message: `Verified against the original truth table (${rows} row${rows === 1 ? "" : "s"}: ${bits}).`,
      rows,
      stepsChecked,
      circuitChecked,
      minimizedChecked: Boolean(minimizedExpr),
    };
  }

  return {
    ok: true,
    input,
    parsed: printExpr(parsed, style),
    steps: reduced.steps,
    nnf: printExpr(reduced.expr, style),
    minimized: minimizedExpr ? printExpr(minimizedExpr, style) : null,
    minimizeError,
    circuitFrom,
    circuit,
    verilog: emitVerilog(circuit),
    jsonText: emitJson(circuit),
    dot: emitDot(circuit),
    svg: renderSvg(circuit),
    verification,
    variables: variables(parsed),
    table: truthTable(parsed, minimizedExpr),
  };
}
