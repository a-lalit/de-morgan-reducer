// Exhaustive truth-table check that the original, the NNF, and the circuit agree.
import { simulate, type Circuit } from "./circuit.ts";
import { evaluate, variables, type Expr } from "./expr.ts";

export const EXHAUSTIVE_LIMIT = 14;

export type Equiv = { equal: boolean; skipped: boolean; rows: number };

export function equivalent(a: Expr, b: Expr, limit = EXHAUSTIVE_LIMIT): Equiv {
  const names = [...new Set([...variables(a), ...variables(b)])].sort();
  if (names.length > limit) return { equal: true, skipped: true, rows: 0 };
  const rows = 2 ** names.length;
  for (let i = 0; i < rows; i += 1) {
    const env: Record<string, 0 | 1> = {};
    for (let b = 0; b < names.length; b += 1) env[names[b]!] = ((i >> b) & 1) as 0 | 1;
    if (evaluate(a, env) !== evaluate(b, env)) return { equal: false, skipped: false, rows };
  }
  return { equal: true, skipped: false, rows };
}

export function circuitMatches(expr: Expr, circuit: Circuit, limit = EXHAUSTIVE_LIMIT): Equiv {
  const names = [...new Set([...variables(expr), ...circuit.inputs])].sort();
  if (names.length > limit) return { equal: true, skipped: true, rows: 0 };
  const rows = 2 ** names.length;
  for (let i = 0; i < rows; i += 1) {
    const env: Record<string, 0 | 1> = {};
    for (let b = 0; b < names.length; b += 1) env[names[b]!] = ((i >> b) & 1) as 0 | 1;
    if (evaluate(expr, env) !== simulate(circuit, env)) return { equal: false, skipped: false, rows };
  }
  return { equal: true, skipped: false, rows };
}
