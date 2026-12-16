// Expression to a shared gate netlist: one inverter per variable, multi-input AND and OR.
import { exprKey, flatten, printExpr, variables, type Expr, type Style } from "./expr.ts";

export type GateType = "AND" | "OR" | "NOT" | "BUF" | "TIE0" | "TIE1";

export type Gate = {
  id: string;
  type: GateType;
  inputs: string[];
  output: string;
};

export type Circuit = {
  module: string;
  expression: string;
  inputs: string[];
  outputs: string[];
  gates: Gate[];
};

const IDENT = /^[A-Za-z_][A-Za-z0-9_]*$/;

function assertIdent(label: string, value: string) {
  if (!IDENT.test(value)) throw new Error(`${label} '${value}' is not a valid identifier`);
}

export type BuildOptions = {
  module?: string;
  outputName?: string;
  style?: Style;
};

export function buildCircuit(expr: Expr, opts: BuildOptions = {}): Circuit {
  const moduleName = opts.module ?? "circuit";
  let outputName = opts.outputName ?? "F";
  const style = opts.style ?? "ascii";
  assertIdent("module name", moduleName);
  assertIdent("output name", outputName);

  const flat = flatten(expr);
  const inputs = variables(flat);
  const gates: Gate[] = [];
  const memo = new Map<string, string>();
  const nets = new Set<string>(inputs);
  const ids = new Set<string>();
  let andN = 0;
  let orN = 0;
  let notN = 0;
  let bufN = 0;

  function claimNet(base: string): string {
    let name = base;
    let i = 2;
    while (nets.has(name)) {
      name = `${base}_${i}`;
      i += 1;
    }
    nets.add(name);
    return name;
  }

  function claimId(base: string): string {
    let name = base;
    let i = 2;
    while (ids.has(name)) {
      name = `${base}_${i}`;
      i += 1;
    }
    ids.add(name);
    return name;
  }

  function compile(x: Expr): string {
    const k = exprKey(x);
    const hit = memo.get(k);
    if (hit) return hit;
    if (x.t === "var") {
      memo.set(k, x.name);
      return x.name;
    }
    if (x.t === "const") {
      const base = x.value ? "tie1" : "tie0";
      const net = claimNet(base);
      const id = claimId(base);
      gates.push({
        id,
        type: x.value ? "TIE1" : "TIE0",
        inputs: [],
        output: net,
      });
      memo.set(k, net);
      return net;
    }
    if (x.t === "not") {
      const inn = compile(x.expr);
      const base = x.expr.t === "var" ? `n_${x.expr.name}` : `n${++notN}`;
      const net = claimNet(base);
      const id = claimId(base);
      gates.push({ id, type: "NOT", inputs: [inn], output: net });
      memo.set(k, net);
      return net;
    }
    const ins = x.args.map(compile);
    const base = x.t === "and" ? `and${++andN}` : `or${++orN}`;
    const net = claimNet(base);
    const id = claimId(base);
    gates.push({ id, type: x.t === "and" ? "AND" : "OR", inputs: ins, output: net });
    memo.set(k, net);
    return net;
  }

  let rootNet = compile(flat);

  function nextFree(base: string): string {
    if (!nets.has(base)) return base;
    let i = 2;
    while (nets.has(`${base}${i}`)) i += 1;
    return `${base}${i}`;
  }

  if (nets.has(outputName) && outputName !== rootNet) outputName = nextFree(outputName);

  if (flat.t === "var") {
    if (outputName === rootNet) outputName = nextFree(outputName);
    const id = claimId(`buf${++bufN}`);
    nets.add(outputName);
    gates.push({ id, type: "BUF", inputs: [rootNet], output: outputName });
    rootNet = outputName;
  } else {
    const gate = [...gates].reverse().find((g) => g.output === rootNet);
    if (!gate) throw new Error("Internal error: root gate missing");
    const usedAsInput = gates.some((g) => g.inputs.includes(rootNet));
    if (usedAsInput) {
      const id = claimId(`buf${++bufN}`);
      if (outputName === rootNet || nets.has(outputName)) outputName = nextFree(outputName);
      nets.add(outputName);
      gates.push({ id, type: "BUF", inputs: [rootNet], output: outputName });
      rootNet = outputName;
    } else if (outputName !== rootNet) {
      nets.delete(rootNet);
      if (nets.has(outputName)) outputName = nextFree(outputName);
      gate.output = outputName;
      nets.add(outputName);
      rootNet = outputName;
    }
  }

  return {
    module: moduleName,
    expression: printExpr(flat, style),
    inputs,
    outputs: [rootNet],
    gates,
  };
}

export function simulate(circuit: Circuit, env: Record<string, 0 | 1>): 0 | 1 {
  const nets: Record<string, 0 | 1> = { ...env };
  for (const input of circuit.inputs) {
    if (nets[input] !== 0 && nets[input] !== 1) {
      throw new Error(`missing input ${input}`);
    }
  }
  for (const g of circuit.gates) {
    if (g.type === "TIE0") nets[g.output] = 0;
    else if (g.type === "TIE1") nets[g.output] = 1;
    else if (g.type === "NOT") nets[g.output] = nets[g.inputs[0]!] === 1 ? 0 : 1;
    else if (g.type === "BUF") nets[g.output] = nets[g.inputs[0]!] === 1 ? 1 : 0;
    else if (g.type === "AND") nets[g.output] = g.inputs.every((i) => nets[i] === 1) ? 1 : 0;
    else nets[g.output] = g.inputs.some((i) => nets[i] === 1) ? 1 : 0;
  }
  const out = circuit.outputs[0]!;
  const bit = nets[out];
  if (bit !== 0 && bit !== 1) throw new Error(`output ${out} was not driven`);
  return bit;
}
