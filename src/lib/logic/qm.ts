// Quine–McCluskey minimization: prime implicants, then Petrick with a greedy fallback.
import { evaluate, flatten, printAscii, variables, type Expr } from "./expr.ts";

export class MinimizeError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "MinimizeError";
  }
}

export type Cube = {
  value: number;
  dashes: number;
  covers: number[];
  lits: number;
};

function popcount(n: number): number {
  let c = 0;
  let x = n;
  while (x) {
    c += x & 1;
    x >>= 1;
  }
  return c;
}

function combine(a: Cube, b: Cube, n: number): Cube | null {
  if (a.dashes !== b.dashes) return null;
  const diff = a.value ^ b.value;
  if ((diff & a.dashes) !== 0) return null;
  if (popcount(diff) !== 1) return null;
  const dashes = a.dashes | diff;
  const value = a.value & ~diff;
  const coverSet = new Set<number>([...a.covers, ...b.covers]);
  const covers = [...coverSet].sort((x, y) => x - y);
  return { value, dashes, covers, lits: n - popcount(dashes) };
}

function cubeKey(c: Cube): string {
  return `${c.value}:${c.dashes}`;
}

function primesFrom(minterms: number[], n: number): Cube[] {
  let current: Cube[] = minterms.map((m) => ({
    value: m,
    dashes: 0,
    covers: [m],
    lits: n,
  }));
  const primes: Cube[] = [];
  const seen = new Set<string>();
  while (current.length) {
    const used = new Set<number>();
    const next = new Map<string, Cube>();
    for (let i = 0; i < current.length; i += 1) {
      for (let j = i + 1; j < current.length; j += 1) {
        const merged = combine(current[i]!, current[j]!, n);
        if (!merged) continue;
        used.add(i);
        used.add(j);
        next.set(cubeKey(merged), merged);
      }
    }
    for (let i = 0; i < current.length; i += 1) {
      if (used.has(i)) continue;
      const k = cubeKey(current[i]!);
      if (!seen.has(k)) {
        seen.add(k);
        primes.push(current[i]!);
      }
    }
    current = [...next.values()];
  }
  return primes;
}

function onset(expr: Expr, vars: string[]): number[] {
  const n = vars.length;
  const mins: number[] = [];
  const total = 2 ** n;
  for (let i = 0; i < total; i += 1) {
    const env: Record<string, 0 | 1> = {};
    for (let b = 0; b < n; b += 1) env[vars[b]!] = ((i >> b) & 1) as 0 | 1;
    if (evaluate(expr, env) === 1) mins.push(i);
  }
  return mins;
}

function signature(cube: Cube, vars: string[]): string {
  const parts: string[] = [];
  for (let b = 0; b < vars.length; b += 1) {
    if ((cube.dashes >> b) & 1) continue;
    const name = vars[b]!;
    parts.push((cube.value >> b) & 1 ? name : `!${name}`);
  }
  return parts.join("&");
}

function removeSupersets(sets: number[][]): number[][] {
  const norm = sets.map((s) => [...new Set(s)].sort((a, b) => a - b));
  norm.sort((a, b) => a.length - b.length || a.join(",").localeCompare(b.join(",")));
  const out: number[][] = [];
  for (const s of norm) {
    if (out.some((prev) => prev.every((x) => s.includes(x)))) continue;
    out.push(s);
  }
  return out;
}

function petrick(clauses: number[][]): number[][] | null {
  let products: number[][] = [[]];
  for (const clause of clauses) {
    if (clause.length === 0) throw new Error("Internal error: minterm has no prime implicant");
    const next: number[][] = [];
    for (const prod of products) {
      for (const lit of clause) {
        next.push(prod.includes(lit) ? prod : [...prod, lit]);
      }
    }
    products = removeSupersets(next);
    if (products.length > 8000) return null;
  }
  return products;
}

function cubeToExpr(cube: Cube, vars: string[]): Expr {
  const lits: Expr[] = [];
  for (let b = 0; b < vars.length; b += 1) {
    if ((cube.dashes >> b) & 1) continue;
    const variable: Expr = { t: "var", name: vars[b]! };
    lits.push((cube.value >> b) & 1 ? variable : { t: "not", expr: variable });
  }
  if (lits.length === 0) return { t: "const", value: 1 };
  if (lits.length === 1) return lits[0]!;
  return { t: "and", args: lits };
}

function better(
  terms: number,
  lits: number,
  sig: string,
  bestT: number,
  bestL: number,
  bestS: string,
): boolean {
  if (terms !== bestT) return terms < bestT;
  if (lits !== bestL) return lits < bestL;
  return bestS === "" || sig < bestS;
}

export function listPrimes(expr: Expr): { vars: string[]; minterms: number[]; primes: Cube[] } {
  const vars = [...variables(expr)].sort();
  if (vars.length > 12) {
    throw new MinimizeError(`Quine-McCluskey hard cap is 12 variables (${vars.length} given)`);
  }
  const minterms = onset(expr, vars);
  return { vars, minterms, primes: primesFrom(minterms, vars.length) };
}

function selectCover(primes: Cube[], minterms: number[], vars: string[]): Cube[] {
  const byMinterm = new Map<number, number[]>();
  for (const m of minterms) byMinterm.set(m, []);
  primes.forEach((p, i) => {
    for (const m of p.covers) byMinterm.get(m)?.push(i);
  });

  const essential = new Set<number>();
  for (const m of minterms) {
    const ps = byMinterm.get(m)!;
    if (ps.length === 1) essential.add(ps[0]!);
  }
  const covered = new Set<number>();
  for (const ei of essential) for (const m of primes[ei]!.covers) covered.add(m);
  const remaining = minterms.filter((m) => !covered.has(m));
  let chosen = [...essential];

  if (remaining.length) {
    const clauses = remaining.map((m) => byMinterm.get(m)!.filter((i) => !essential.has(i)));
    const solutions = petrick(clauses);
    if (!solutions) {
      const left = new Set(remaining);
      const pool = primes.map((_, i) => i).filter((i) => !essential.has(i));
      while (left.size) {
        let best = -1;
        let bestCover = -1;
        let bestLits = Infinity;
        let bestSig = "";
        for (const i of pool) {
          if (chosen.includes(i)) continue;
          let sc = 0;
          for (const m of primes[i]!.covers) if (left.has(m)) sc += 1;
          if (sc === 0) continue;
          const sig = signature(primes[i]!, vars);
          const lc = primes[i]!.lits;
          if (
            sc > bestCover ||
            (sc === bestCover && lc < bestLits) ||
            (sc === bestCover && lc === bestLits && (bestSig === "" || sig < bestSig))
          ) {
            best = i;
            bestCover = sc;
            bestLits = lc;
            bestSig = sig;
          }
        }
        if (best < 0) throw new Error("Internal error: greedy cover stalled");
        chosen.push(best);
        for (const m of primes[best]!.covers) left.delete(m);
      }
    } else {
      let bestSol: number[] | null = null;
      let bestT = Infinity;
      let bestL = Infinity;
      let bestS = "";
      for (const sol of solutions) {
        const all = [...essential, ...sol];
        const terms = all.length;
        const lits = all.reduce((s, i) => s + primes[i]!.lits, 0);
        const sig = all
          .map((i) => signature(primes[i]!, vars))
          .sort()
          .join("|");
        if (better(terms, lits, sig, bestT, bestL, bestS)) {
          bestSol = sol;
          bestT = terms;
          bestL = lits;
          bestS = sig;
        }
      }
      chosen = [...essential, ...(bestSol ?? [])];
    }
  }

  return chosen.map((i) => primes[i]!);
}

function cubesToExpr(cubes: Cube[], vars: string[]): Expr {
  if (cubes.length === 0) return { t: "const", value: 0 };
  const terms = cubes.map((c) => cubeToExpr(c, vars));
  if (terms.some((t) => t.t === "const" && t.value === 1)) return { t: "const", value: 1 };
  terms.sort((a, b) => {
    const pa = printAscii(a);
    const pb = printAscii(b);
    return pa < pb ? -1 : pa > pb ? 1 : 0;
  });
  if (terms.length === 1) return terms[0]!;
  return { t: "or", args: terms };
}

export function minimize(expr: Expr, limit = 10): Expr {
  const vars = [...variables(expr)].sort();
  if (vars.length > 12) {
    throw new MinimizeError(`Quine-McCluskey hard cap is 12 variables (${vars.length} given)`);
  }
  if (vars.length > limit) {
    throw new MinimizeError(
      `Quine-McCluskey limit is ${limit} variables (${vars.length} given). The hard cap is 12.`,
    );
  }
  if (vars.length === 0) return { t: "const", value: evaluate(expr, {}) };
  const minterms = onset(expr, vars);
  if (minterms.length === 0) return { t: "const", value: 0 };
  if (minterms.length === 2 ** vars.length) return { t: "const", value: 1 };
  const primes = primesFrom(minterms, vars.length);
  const cover = selectCover(primes, minterms, vars);
  return flatten(cubesToExpr(cover, vars));
}
