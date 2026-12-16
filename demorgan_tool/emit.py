"""Verilog, JSON, and Graphviz DOT emitters."""

from __future__ import annotations

import json

from demorgan_tool.circuit import Circuit

_PRIMS = {"AND": "and", "OR": "or", "NOT": "not", "BUF": "buf"}


def emit_verilog(circuit: Circuit) -> str:
    """Structural Verilog. Ends with a newline."""
    lines = [f"module {circuit.module}("]
    ports = [f"  input {name}" for name in circuit.inputs]
    ports += [f"  output {name}" for name in circuit.outputs]
    lines.append(",\n".join(ports))
    lines.append(");")
    ports_out = set(circuit.outputs)
    for gate in circuit.gates:
        if gate.output not in ports_out:
            lines.append(f"  wire {gate.output};")
    for gate in circuit.gates:
        if gate.type == "TIE0":
            lines.append(f"  assign {gate.output} = 1'b0;")
        elif gate.type == "TIE1":
            lines.append(f"  assign {gate.output} = 1'b1;")
        else:
            prim = _PRIMS[gate.type]
            pins = ", ".join([gate.output, *gate.inputs])
            lines.append(f"  {prim} {gate.id} ({pins});")
    lines.append("endmodule")
    return "\n".join(lines) + "\n"


def emit_json(circuit: Circuit) -> str:
    """Pretty JSON netlist plus a trailing newline."""
    payload = {
        "module": circuit.module,
        "expression": circuit.expression,
        "inputs": list(circuit.inputs),
        "outputs": list(circuit.outputs),
        "gates": [
            {
                "id": gate.id,
                "type": gate.type,
                "inputs": list(gate.inputs),
                "output": gate.output,
            }
            for gate in circuit.gates
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _dot_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _dot_ident(prefix: str, name: str, used: set[str]) -> str:
    safe = []
    for ch in name:
        if ch.isalnum() or ch == "_":
            safe.append(ch)
        else:
            safe.append("_")
    base = prefix + "".join(safe)
    if not base or base[0].isdigit():
        base = prefix + "n" + base
    cand = base
    k = 2
    while cand in used:
        cand = f"{base}_{k}"
        k += 1
    used.add(cand)
    return cand


def emit_dot(circuit: Circuit) -> str:
    """Graphviz digraph, left to right. Ends with a newline."""
    used: set[str] = set()
    lines = [f"digraph {circuit.module} {{", "  rankdir=LR;"]
    lines.append(f'  label="{_dot_escape(circuit.expression)}";')
    node_of_net: dict[str, str] = {}
    gate_node: dict[str, str] = {}

    for name in circuit.inputs:
        nid = _dot_ident("in_", name, used)
        node_of_net[name] = nid
        lines.append(f'  {nid} [shape=plaintext, label="{_dot_escape(name)}"];')

    for gate in circuit.gates:
        gid = _dot_ident("g_", gate.id, used)
        gate_node[gate.id] = gid
        label = f"{gate.type} {gate.id}"
        lines.append(f'  {gid} [shape=box, label="{_dot_escape(label)}"];')
        node_of_net[gate.output] = gid

    for gate in circuit.gates:
        dst = gate_node[gate.id]
        for net in gate.inputs:
            src = node_of_net.get(net)
            if src is None:
                continue
            lines.append(f"  {src} -> {dst};")

    for out in circuit.outputs:
        driver = next((g for g in circuit.gates if g.output == out), None)
        if driver is None:
            continue
        if out != driver.id:
            oid = _dot_ident("out_", out, used)
            lines.append(f'  {oid} [shape=plaintext, label="{_dot_escape(out)}"];')
            lines.append(f"  {gate_node[driver.id]} -> {oid};")
    lines.append("}")
    return "\n".join(lines) + "\n"
