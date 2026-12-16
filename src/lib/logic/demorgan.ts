// De Morgan rewrite steps. Each step pushes one outermost negation inward.
import { flatten, isNnf, printExpr, type Expr, type Style } from "./expr.ts";

export type RuleId = "R1" | "R2" | "R3" | "R4";

export const RULE_NAMES: Record<RuleId, string> = {
  R1: "NOT over AND",
  R2: "NOT over OR",
  R3: "double negation",
  R4: "constants",
};

export type Step = {
  number: number;
  rule: RuleId;
  ruleName: string;
  before: string;
  after: string;
  expression: string;
  expr: Expr;
};

function ruleAt(e: Expr): RuleId | null {
  if (e.t !== "not") return null;
  if (e.expr.t === "and") return "R1";
  if (e.expr.t === "or") return "R2";
  if (e.expr.t === "not") return "R3";
  if (e.expr.t === "const") return "R4";
  return null;
}

function applyRule(e: Expr): Expr {
  if (e.t !== "not") throw new Error("internal: rule on non-NOT");
  const c = e.expr;
  if (c.t === "and") return { t: "or", args: c.args.map((a) => ({ t: "not" as const, expr: a })) };
  if (c.t === "or") return { t: "and", args: c.args.map((a) => ({ t: "not" as const, expr: a })) };
  if (c.t === "not") return c.expr;
  if (c.t === "const") return { t: "const", value: c.value === 1 ? 0 : 1 };
  throw new Error("internal: NOT has no De Morgan rule");
}

type Hit = { next: Expr; before: Expr; after: Expr; rule: RuleId };

function rewrite(e: Expr): Hit | null {
  const rule = ruleAt(e);
  if (rule) {
    const after = applyRule(e);
    return { next: after, before: e, after, rule };
  }
  if (e.t === "not") {
    const inner = rewrite(e.expr);
    if (!inner) return null;
    return { ...inner, next: { t: "not", expr: inner.next } };
  }
  if (e.t === "and" || e.t === "or") {
    for (let i = 0; i < e.args.length; i += 1) {
      const inner = rewrite(e.args[i]!);
      if (!inner) continue;
      const args = e.args.slice();
      args[i] = inner.next;
      const next = e.t === "and" ? { t: "and" as const, args } : { t: "or" as const, args };
      return { ...inner, next };
    }
  }
  return null;
}

export function reduceDemorgan(expr: Expr, style: Style = "ascii"): { expr: Expr; steps: Step[] } {
  let cur = flatten(expr);
  const steps: Step[] = [];
  const seen = new Set<string>();
  seen.add(printExpr(cur, "ascii"));

  for (let n = 1; n < 100000; n += 1) {
    const hit = rewrite(cur);
    if (!hit) break;
    const flat = flatten(hit.next);
    const printed = printExpr(flat, style);
    const canonical = printExpr(flat, "ascii");
    if (seen.has(canonical)) {
      throw new Error("Internal error: De Morgan rewrite did not progress");
    }
    seen.add(canonical);
    steps.push({
      number: n,
      rule: hit.rule,
      ruleName: RULE_NAMES[hit.rule],
      before: printExpr(hit.before, style),
      after: printExpr(flatten(hit.after), style),
      expression: printed,
      expr: flat,
    });
    cur = flat;
  }

  if (!isNnf(cur)) {
    throw new Error("Internal error: reduction stopped before negation normal form");
  }
  return { expr: cur, steps };
}
