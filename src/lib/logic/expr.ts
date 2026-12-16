// Boolean AST: variables, constants, NOT, AND, and OR, plus printers and evaluation.
export type Expr =
  | { readonly t: "var"; readonly name: string }
  | { readonly t: "const"; readonly value: 0 | 1 }
  | { readonly t: "not"; readonly expr: Expr }
  | { readonly t: "and"; readonly args: readonly Expr[] }
  | { readonly t: "or"; readonly args: readonly Expr[] };

export type Style = "ascii" | "verilog" | "overbar";
export type VarMode = "single" | "multi";

export function v(name: string): Expr {
  return { t: "var", name };
}

export function flatten(e: Expr): Expr {
  if (e.t === "not") return { t: "not", expr: flatten(e.expr) };
  if (e.t === "and" || e.t === "or") {
    const acc: Expr[] = [];
    for (const a of e.args) {
      const f = flatten(a);
      if (f.t === e.t) acc.push(...f.args);
      else acc.push(f);
    }
    if (acc.length === 1) return acc[0]!;
    if (acc.length === 0) return { t: "const", value: e.t === "and" ? 1 : 0 };
    return e.t === "and" ? { t: "and", args: acc } : { t: "or", args: acc };
  }
  return e;
}

export function variables(e: Expr): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  const walk = (x: Expr) => {
    if (x.t === "var") {
      if (!seen.has(x.name)) {
        seen.add(x.name);
        out.push(x.name);
      }
      return;
    }
    if (x.t === "not") walk(x.expr);
    else if (x.t === "and" || x.t === "or") x.args.forEach(walk);
  };
  walk(e);
  return out;
}

export function evaluate(e: Expr, env: Record<string, 0 | 1>): 0 | 1 {
  switch (e.t) {
    case "var":
      return env[e.name] ?? 0;
    case "const":
      return e.value;
    case "not":
      return evaluate(e.expr, env) === 1 ? 0 : 1;
    case "and":
      return e.args.every((a) => evaluate(a, env) === 1) ? 1 : 0;
    case "or":
      return e.args.some((a) => evaluate(a, env) === 1) ? 1 : 0;
  }
}

function prec(e: Expr): number {
  if (e.t === "var" || e.t === "const") return 3;
  if (e.t === "not") return 2;
  if (e.t === "and") return 1;
  return 0;
}

function wrap(e: Expr, parent: number, body: string): string {
  return prec(e) < parent ? `(${body})` : body;
}

export function printAscii(e: Expr): string {
  const fmt = (x: Expr, parent: number): string => {
    if (x.t === "var") return wrap(x, parent, x.name);
    if (x.t === "const") return wrap(x, parent, String(x.value));
    if (x.t === "not") return wrap(x, parent, "!" + fmt(x.expr, 2));
    if (x.t === "and") return wrap(x, parent, x.args.map((a) => fmt(a, 1)).join(" & "));
    return wrap(x, parent, x.args.map((a) => fmt(a, 0)).join(" | "));
  };
  return fmt(e, -1);
}

export function printVerilog(e: Expr): string {
  const fmt = (x: Expr, parent: number): string => {
    if (x.t === "var") return wrap(x, parent, x.name);
    if (x.t === "const") return wrap(x, parent, String(x.value));
    if (x.t === "not") return wrap(x, parent, "!" + fmt(x.expr, 2));
    if (x.t === "and") return wrap(x, parent, x.args.map((a) => fmt(a, 1)).join(" && "));
    return wrap(x, parent, x.args.map((a) => fmt(a, 0)).join(" || "));
  };
  return fmt(e, -1);
}

function hasLongVar(e: Expr): boolean {
  if (e.t === "var") return e.name.length > 1;
  if (e.t === "not") return hasLongVar(e.expr);
  if (e.t === "and" || e.t === "or") return e.args.some(hasLongVar);
  return false;
}

export function printOverbar(e: Expr): string {
  const rec = (x: Expr): string => {
    if (x.t === "var") return x.name;
    if (x.t === "const") return String(x.value);
    if (x.t === "not") {
      const child = x.expr;
      if (child.t === "var" || child.t === "const" || child.t === "not") return rec(child) + "'";
      return `(${rec(child)})'`;
    }
    if (x.t === "or") return x.args.map(rec).join(" + ");
    const parts = x.args.map((a) => (a.t === "or" ? `(${rec(a)})` : rec(a)));
    return hasLongVar(x) ? parts.join(" · ") : parts.join("");
  };
  return rec(e);
}

export function printExpr(e: Expr, style: Style = "ascii"): string {
  if (style === "verilog") return printVerilog(e);
  if (style === "overbar") return printOverbar(e);
  return printAscii(e);
}

export function exprKey(e: Expr): string {
  return JSON.stringify(e);
}

export function isNnf(e: Expr): boolean {
  if (e.t === "not") return e.expr.t === "var";
  if (e.t === "and" || e.t === "or") return e.args.every(isNnf);
  return true;
}
