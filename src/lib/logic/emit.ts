// Structural Verilog, a JSON netlist, and a Graphviz DOT graph for one circuit.
import type { Circuit } from "./circuit.ts";

function escDot(s: string): string {
  return s.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
}

export function emitVerilog(c: Circuit): string {
  const lines: string[] = [];
  lines.push(`module ${c.module}(`);
  const ports: string[] = [];
  for (const name of c.inputs) ports.push(`  input ${name}`);
  for (const name of c.outputs) ports.push(`  output ${name}`);
  lines.push(ports.join(",\n"));
  lines.push(");");
  const portsSet = new Set([...c.inputs, ...c.outputs]);
  const wires: string[] = [];
  const seen = new Set<string>();
  for (const g of c.gates) {
    if (portsSet.has(g.output) || seen.has(g.output)) continue;
    seen.add(g.output);
    wires.push(g.output);
  }
  for (const w of wires) lines.push(`  wire ${w};`);
  for (const g of c.gates) {
    if (g.type === "TIE0") {
      lines.push(`  assign ${g.output} = 1'b0;`);
      continue;
    }
    if (g.type === "TIE1") {
      lines.push(`  assign ${g.output} = 1'b1;`);
      continue;
    }
    const prim = g.type === "AND" ? "and" : g.type === "OR" ? "or" : g.type === "NOT" ? "not" : "buf";
    lines.push(`  ${prim} ${g.id} (${[g.output, ...g.inputs].join(", ")});`);
  }
  lines.push("endmodule");
  return `${lines.join("\n")}\n`;
}

export function emitJson(c: Circuit): string {
  return `${JSON.stringify(
    {
      module: c.module,
      expression: c.expression,
      inputs: c.inputs,
      outputs: c.outputs,
      gates: c.gates.map((g) => ({
        id: g.id,
        type: g.type,
        inputs: g.inputs,
        output: g.output,
      })),
    },
    null,
    2,
  )}\n`;
}

export function emitDot(c: Circuit): string {
  const lines: string[] = [];
  lines.push(`digraph ${c.module} {`);
  lines.push("  rankdir=LR;");
  lines.push('  node [fontname="IBM Plex Mono"];');
  for (const name of c.inputs) {
    lines.push(`  "${escDot(name)}" [shape=box,label="${escDot(name)}"];`);
  }
  for (const g of c.gates) {
    lines.push(`  "${escDot(g.id)}" [shape=box,label="${escDot(g.type)}\\n${escDot(g.id)}"];`);
  }
  const driver = new Map<string, string>();
  for (const name of c.inputs) driver.set(name, name);
  for (const g of c.gates) driver.set(g.output, g.id);
  for (const g of c.gates) {
    for (const inp of g.inputs) {
      const src = driver.get(inp);
      if (!src) continue;
      lines.push(`  "${escDot(src)}" -> "${escDot(g.id)}";`);
    }
  }
  for (const out of c.outputs) {
    const src = driver.get(out);
    if (!src || src === out) continue;
    lines.push(`  "${escDot(out)}" [shape=box,label="${escDot(out)}"];`);
    lines.push(`  "${escDot(src)}" -> "${escDot(out)}";`);
  }
  lines.push("}");
  return `${lines.join("\n")}\n`;
}
