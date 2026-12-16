"""Textbook schematic layout and pure-Python SVG.

``render_scene`` returns width, height, and drawing primitives. ``render_svg``
turns that scene into well-formed SVG. Both the file export and a Tkinter
canvas can consume the same list.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from demorgan_tool.circuit import Circuit, Gate

PAPER = "#f3f0e8"
INK = "#1c1915"
ACCENT = "#0f6e62"
FAINT = "#5c564e"
GATE_FILL = "#f7f5f0"

_STROKE = 1.7


@dataclass
class _Node:
    nid: str
    kind: str
    level: int
    w: float
    h: float
    fanin: int
    label: str
    serial: int
    preds: list["_Node"] = field(default_factory=list)
    succs: list["_Node"] = field(default_factory=list)
    x: float = 0.0
    y: float = 0.0
    pos: int = 0
    gate: Gate | None = None
    bubble: float = 0.0


def _and_size(fanin: int) -> tuple[float, float]:
    h = float(max(48, 20 + (fanin - 1) * 16))
    w = 28.0 + h / 2.0
    return w, h


def _or_size(fanin: int) -> tuple[float, float]:
    h = float(max(48, 20 + (fanin - 1) * 16))
    return 72.0, h


def _gate_size(kind: str, fanin: int) -> tuple[float, float, float]:
    """Return width, height, and NOT bubble radius (0 if none)."""
    if kind == "AND":
        w, h = _and_size(max(fanin, 2))
        return w, h, 0.0
    if kind == "OR":
        w, h = _or_size(max(fanin, 2))
        return w, h, 0.0
    if kind == "NOT":
        return 46.0, 40.0, 6.0
    if kind == "BUF":
        return 40.0, 36.0, 0.0
    if kind in ("TIE0", "TIE1"):
        return 40.0, 32.0, 0.0
    return 40.0, 32.0, 0.0


def _text_width(text: str, size: float) -> float:
    return max(8.0, len(text) * size * 0.62)


def _pin_ys(top: float, height: float, n: int) -> list[float]:
    if n <= 0:
        return []
    if n == 1:
        return [top + height / 2.0]
    span = (n - 1) * 16.0
    start = top + (height - span) / 2.0
    return [start + i * 16.0 for i in range(n)]


def _fmt(value: float) -> str:
    text = f"{value:.2f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _and_path(x: float, y: float, w: float, h: float) -> str:
    r = h / 2.0
    body = x + 28.0
    k = r * 0.5522847498
    top = y
    bot = y + h
    mid = y + r
    right = body + r
    return (
        f"M {_fmt(x)} {_fmt(top)} "
        f"L {_fmt(x)} {_fmt(bot)} "
        f"L {_fmt(body)} {_fmt(bot)} "
        f"C {_fmt(body + k)} {_fmt(bot)} {_fmt(right)} {_fmt(mid + k)} {_fmt(right)} {_fmt(mid)} "
        f"C {_fmt(right)} {_fmt(mid - k)} {_fmt(body + k)} {_fmt(top)} {_fmt(body)} {_fmt(top)} "
        f"Z"
    )


def _or_path(x: float, y: float, w: float, h: float) -> str:
    tip_x = x + w
    tip_y = y + h / 2.0
    back = x + 10.0
    return (
        f"M {_fmt(back)} {_fmt(y)} "
        f"C {_fmt(x + w * 0.55)} {_fmt(y)} {_fmt(x + w * 0.72)} {_fmt(y + h * 0.18)} {_fmt(tip_x)} {_fmt(tip_y)} "
        f"C {_fmt(x + w * 0.72)} {_fmt(y + h * 0.82)} {_fmt(x + w * 0.55)} {_fmt(y + h)} {_fmt(back)} {_fmt(y + h)} "
        f"C {_fmt(x + 34)} {_fmt(y + h * 0.78)} {_fmt(x + 34)} {_fmt(y + h * 0.22)} {_fmt(back)} {_fmt(y)} "
        f"Z"
    )


def _tri_path(x: float, y: float, w: float, h: float, inset: float) -> str:
    tip_x = x + w - inset
    tip_y = y + h / 2.0
    return (
        f"M {_fmt(x)} {_fmt(y)} "
        f"L {_fmt(tip_x)} {_fmt(tip_y)} "
        f"L {_fmt(x)} {_fmt(y + h)} Z"
    )


def _build_nodes(circuit: Circuit) -> tuple[list[_Node], dict[str, _Node], _Node | None]:
    drivers: dict[str, _Node] = {}
    nodes: list[_Node] = []
    serial = 0
    for name in circuit.inputs:
        node = _Node(
            nid=f"in:{name}",
            kind="in",
            level=0,
            w=0.0,
            h=28.0,
            fanin=0,
            label=name,
            serial=serial,
        )
        serial += 1
        drivers[name] = node
        nodes.append(node)
    gate_nodes: dict[str, _Node] = {}
    for gate in circuit.gates:
        if gate.inputs:
            level = max(drivers[net].level for net in gate.inputs) + 1
        else:
            level = 1
        fanin = len(gate.inputs)
        w, h, bubble = _gate_size(gate.type, fanin)
        label = "1" if gate.type == "TIE1" else "0" if gate.type == "TIE0" else gate.id
        node = _Node(
            nid=f"g:{gate.id}",
            kind=gate.type,
            level=level,
            w=w,
            h=h,
            fanin=fanin,
            label=label,
            serial=serial,
            gate=gate,
            bubble=bubble,
        )
        serial += 1
        for net in gate.inputs:
            src = drivers[net]
            node.preds.append(src)
            src.succs.append(node)
        drivers[gate.output] = node
        gate_nodes[gate.id] = node
        nodes.append(node)
    root = None
    if circuit.outputs:
        root = drivers.get(circuit.outputs[0])
    return nodes, drivers, root


def _order_levels(nodes: list[_Node]) -> dict[int, list[_Node]]:
    levels: dict[int, list[_Node]] = {}
    for node in nodes:
        levels.setdefault(node.level, []).append(node)
    for group in levels.values():
        group.sort(key=lambda n: n.serial)

    def reindex() -> None:
        for group in levels.values():
            for i, node in enumerate(group):
                node.pos = i

    reindex()
    if not levels:
        return levels
    keys = sorted(levels)
    lo, hi = keys[0], keys[-1]
    for _ in range(4):
        for lev in keys:
            if lev == lo:
                continue
            levels[lev].sort(
                key=lambda n: (
                    (sum(p.pos for p in n.preds) / len(n.preds)) if n.preds else n.pos,
                    n.serial,
                )
            )
            reindex()
        for lev in reversed(keys):
            if lev == hi:
                continue
            levels[lev].sort(
                key=lambda n: (
                    (sum(s.pos for s in n.succs) / len(n.succs)) if n.succs else n.pos,
                    n.serial,
                )
            )
            reindex()
    return levels


def _place(levels: dict[int, list[_Node]], circuit: Circuit) -> dict[str, float]:
    top = 56.0
    gap = 26.0
    for group in levels.values():
        y = top
        for node in group:
            node.y = y
            extra = 0.0 if node.kind == "in" else 14.0
            y += node.h + gap + extra
    bottoms = []
    for group in levels.values():
        if not group:
            continue
        last = group[-1]
        extra = 0.0 if last.kind == "in" else 14.0
        bottoms.append(last.y + last.h + extra - group[0].y)
    max_span = max(bottoms) if bottoms else 0.0
    for group in levels.values():
        if not group:
            continue
        last = group[-1]
        extra = 0.0 if last.kind == "in" else 14.0
        span = last.y + last.h + extra - group[0].y
        slack = (max_span - span) / 2.0
        for node in group:
            node.y += slack
    label_size = 15.0
    labels = [n.label for n in levels.get(0, [])]
    label_w = max((_text_width(text, label_size) for text in labels), default=0.0)
    input_right = 20.0 + label_w
    for node in levels.get(0, []):
        node.x = input_right
    x = input_right + 48.0
    gate_levels = [lev for lev in sorted(levels) if lev > 0]
    for lev in gate_levels:
        group = levels[lev]
        max_w = max(n.w for n in group)
        for node in group:
            node.x = x
        x += max_w + 56.0
    out_name = circuit.outputs[0] if circuit.outputs else "F"
    out_w = _text_width(out_name, label_size)
    title_w = _text_width(circuit.expression, 16.0) + 32.0
    width = max(x + out_w + 24.0, title_w, input_right + 80.0)
    content_bottom = top
    for node in levels.get(0, []) + [n for lev in gate_levels for n in levels[lev]]:
        cap = 0.0 if node.kind == "in" else 16.0
        content_bottom = max(content_bottom, node.y + node.h + cap)
    return {
        "width": width,
        "input_right": input_right,
        "content_bottom": content_bottom,
        "columns_right": x,
    }


def _out_pin(node: _Node) -> tuple[float, float]:
    if node.kind == "in":
        return (node.x, node.y + node.h / 2.0)
    return (node.x + node.w, node.y + node.h / 2.0)


def _in_pins(node: _Node) -> list[tuple[float, float]]:
    ys = _pin_ys(node.y, node.h, node.fanin)
    return [(node.x, y) for y in ys]


def render_scene(circuit: Circuit) -> dict[str, object]:
    """Lay out ``circuit`` as a list of drawing primitives."""
    nodes, _drivers, root = _build_nodes(circuit)
    levels = _order_levels(nodes)
    metrics = _place(levels, circuit)
    items: list[dict[str, object]] = []
    wires: list[tuple[_Node, tuple[float, float], _Node, tuple[float, float], int, int]] = []
    fanout: dict[int, int] = {}

    for node in nodes:
        if node.gate is None:
            continue
        pins = _in_pins(node)
        for index, net in enumerate(node.gate.inputs):
            # Preds were appended in input order, including duplicates.
            src = node.preds[index]
            sp = _out_pin(src)
            dp = pins[index]
            wires.append((src, sp, node, dp, src.level, node.level))
            fanout[id(src)] = fanout.get(id(src), 0) + 1

    def _col_right(level: int) -> float:
        group = levels.get(level, [])
        if not group:
            return float(metrics["input_right"])
        if level == 0:
            return max(node.x + node.w for node in group)
        return max(node.x + node.w for node in group)

    def _col_left(level: int) -> float:
        group = levels.get(level, [])
        if not group:
            return _col_right(level - 1) + 56.0 if level > 0 else 0.0
        return min(node.x for node in group)

    adjacent: dict[tuple[int, int], list[int]] = {}
    distant: list[int] = []
    for i, (_s, _sp, _d, _dp, sl, dl) in enumerate(wires):
        if dl == sl + 1:
            adjacent.setdefault((sl, dl), []).append(i)
        else:
            distant.append(i)

    def _wire_key(i: int) -> tuple[float, float, int]:
        _s, sp, _d, dp, _sl, _dl = wires[i]
        return (sp[1], dp[1], i)

    polylines: list[list[list[float]]] = []
    for sl, dl in sorted(adjacent):
        idxs = sorted(adjacent[(sl, dl)], key=_wire_key)
        if not idxs:
            continue
        left_bound = _col_right(sl) + 6.0
        right_bound = _col_left(dl) - 6.0
        if right_bound <= left_bound:
            right_bound = left_bound + 8.0
        span = right_bound - left_bound
        for slot, i in enumerate(idxs):
            _s, sp, _d, dp, _sl, _dl = wires[i]
            if abs(sp[1] - dp[1]) < 0.75:
                polylines.append([[sp[0], sp[1]], [dp[0], dp[1]]])
            else:
                lane = left_bound + span * (slot + 1) / (len(idxs) + 1)
                polylines.append(
                    [[sp[0], sp[1]], [lane, sp[1]], [lane, dp[1]], [dp[0], dp[1]]]
                )

    track_top = float(metrics["content_bottom"]) + 18.0
    distant_sorted = sorted(distant, key=_wire_key)
    # Spread vertical drops inside the free channel beside each column so a
    # long wire never cuts through a gate body.
    for slot, i in enumerate(distant_sorted):
        _s, sp, dst, dp, sl, dl = wires[i]
        track_y = track_top + slot * 14.0
        src_left = _col_right(sl) + 8.0
        src_right = _col_left(sl + 1) - 8.0 if (sl + 1) in levels else src_left + 24.0
        if src_right <= src_left:
            src_right = src_left + 8.0
        dst_left_b = _col_right(dl - 1) + 8.0 if dl - 1 >= 0 else dp[0] - 24.0
        dst_right_b = _col_left(dl) - 8.0
        if dst_right_b <= dst_left_b:
            dst_right_b = dst_left_b + 8.0
        # Distinct tracks get distinct x positions inside the channel.
        frac = (slot + 1) / (len(distant_sorted) + 1)
        sx = src_left + (src_right - src_left) * frac
        dx = dst_left_b + (dst_right_b - dst_left_b) * (1.0 - frac)
        polylines.append(
            [
                [sp[0], sp[1]],
                [sx, sp[1]],
                [sx, track_y],
                [dx, track_y],
                [dx, dp[1]],
                [dp[0], dp[1]],
            ]
        )

    for pts in polylines:
        items.append(
            {
                "op": "polyline",
                "points": pts,
                "stroke": INK,
                "fill": "none",
                "stroke_width": _STROKE,
            }
        )

    if root is not None and root.kind != "in":
        sp = _out_pin(root)
        end_x = sp[0] + 16.0
        items.append(
            {
                "op": "polyline",
                "points": [[sp[0], sp[1]], [end_x, sp[1]]],
                "stroke": INK,
                "fill": "none",
                "stroke_width": _STROKE,
            }
        )
        out_name = circuit.outputs[0]
        items.append(
            {
                "op": "text",
                "x": end_x + 6.0,
                "y": sp[1],
                "text": out_name,
                "fill": INK,
                "size": 15,
                "anchor": "start",
            }
        )
    elif root is not None and root.kind == "in":
        # A bare input should not occur: variables are buffered.
        pass

    for node in nodes:
        if node.kind == "in":
            continue
        _draw_gate(items, node)

    for node in nodes:
        if fanout.get(id(node), 0) >= 2:
            px, py = _out_pin(node)
            items.append(
                {
                    "op": "circle",
                    "cx": px,
                    "cy": py,
                    "r": 3.5,
                    "fill": ACCENT,
                    "stroke": ACCENT,
                }
            )

    for node in nodes:
        if node.kind == "in":
            px, py = _out_pin(node)
            items.append(
                {
                    "op": "text",
                    "x": px - 8.0,
                    "y": py,
                    "text": node.label,
                    "fill": INK,
                    "size": 15,
                    "anchor": "end",
                }
            )
        else:
            items.append(
                {
                    "op": "text",
                    "x": node.x + node.w / 2.0,
                    "y": node.y + node.h + 11.0,
                    "text": node.gate.id if node.gate else node.label,
                    "fill": FAINT,
                    "size": 10,
                    "anchor": "middle",
                }
            )

    raw_bottom = float(metrics["content_bottom"]) + 18.0 + len(distant_sorted) * 14.0 + 28.0
    width = int(math.ceil(float(metrics["width"])))
    height = int(math.ceil(raw_bottom))
    items.insert(
        0,
        {
            "op": "text",
            "x": 16.0,
            "y": 26.0,
            "text": circuit.expression,
            "fill": INK,
            "size": 16,
            "anchor": "start",
        },
    )
    items.insert(
        0,
        {
            "op": "rect",
            "x": 0,
            "y": 0,
            "width": width,
            "height": height,
            "fill": PAPER,
            "stroke": "none",
        },
    )
    return {"width": width, "height": height, "items": items}


def _draw_gate(items: list[dict[str, object]], node: _Node) -> None:
    x, y, w, h = node.x, node.y, node.w, node.h
    if node.kind == "AND":
        items.append(
            {
                "op": "path",
                "d": _and_path(x, y, w, h),
                "fill": GATE_FILL,
                "stroke": INK,
                "stroke_width": _STROKE,
            }
        )
    elif node.kind == "OR":
        items.append(
            {
                "op": "path",
                "d": _or_path(x, y, w, h),
                "fill": GATE_FILL,
                "stroke": INK,
                "stroke_width": _STROKE,
            }
        )
    elif node.kind == "NOT":
        br = node.bubble or 6.0
        items.append(
            {
                "op": "path",
                "d": _tri_path(x, y, w, h, 2 * br),
                "fill": GATE_FILL,
                "stroke": INK,
                "stroke_width": _STROKE,
            }
        )
        items.append(
            {
                "op": "circle",
                "cx": x + w - br,
                "cy": y + h / 2.0,
                "r": br,
                "fill": ACCENT,
                "stroke": ACCENT,
            }
        )
    elif node.kind == "BUF":
        items.append(
            {
                "op": "path",
                "d": _tri_path(x, y, w, h, 0.0),
                "fill": GATE_FILL,
                "stroke": INK,
                "stroke_width": _STROKE,
            }
        )
    elif node.kind in ("TIE0", "TIE1"):
        items.append(
            {
                "op": "rect",
                "x": x,
                "y": y,
                "width": w,
                "height": h,
                "rx": 8,
                "fill": GATE_FILL,
                "stroke": INK,
                "stroke_width": _STROKE,
            }
        )
        items.append(
            {
                "op": "text",
                "x": x + w / 2.0,
                "y": y + h / 2.0,
                "text": "1" if node.kind == "TIE1" else "0",
                "fill": INK,
                "size": 16,
                "anchor": "middle",
            }
        )


def _add_item(parent: ET.Element, item: dict[str, object]) -> None:
    op = item["op"]
    if op == "rect":
        el = ET.SubElement(parent, "rect")
        el.set("x", _fmt(float(item["x"])))
        el.set("y", _fmt(float(item["y"])))
        el.set("width", _fmt(float(item["width"])))
        el.set("height", _fmt(float(item["height"])))
        el.set("fill", str(item.get("fill", "none")))
        stroke = item.get("stroke", None)
        if stroke and stroke != "none":
            el.set("stroke", str(stroke))
            el.set("stroke-width", _fmt(float(item.get("stroke_width", _STROKE))))
        if "rx" in item:
            el.set("rx", _fmt(float(item["rx"])))
            el.set("ry", _fmt(float(item.get("ry", item["rx"]))))
    elif op == "path":
        el = ET.SubElement(parent, "path")
        el.set("d", str(item["d"]))
        el.set("fill", str(item.get("fill", "none")))
        el.set("stroke", str(item.get("stroke", INK)))
        el.set("stroke-width", _fmt(float(item.get("stroke_width", _STROKE))))
        el.set("stroke-linejoin", "round")
        el.set("stroke-linecap", "round")
    elif op == "polyline":
        el = ET.SubElement(parent, "polyline")
        pts = item["points"]
        el.set("points", " ".join(f"{_fmt(float(p[0]))},{_fmt(float(p[1]))}" for p in pts))  # type: ignore[index]
        el.set("fill", "none")
        el.set("stroke", str(item.get("stroke", INK)))
        el.set("stroke-width", _fmt(float(item.get("stroke_width", _STROKE))))
        el.set("stroke-linejoin", "round")
        el.set("stroke-linecap", "round")
    elif op == "circle":
        el = ET.SubElement(parent, "circle")
        el.set("cx", _fmt(float(item["cx"])))
        el.set("cy", _fmt(float(item["cy"])))
        el.set("r", _fmt(float(item["r"])))
        el.set("fill", str(item.get("fill", ACCENT)))
        stroke = item.get("stroke", None)
        if stroke:
            el.set("stroke", str(stroke))
    elif op == "text":
        el = ET.SubElement(parent, "text")
        el.set("x", _fmt(float(item["x"])))
        el.set("y", _fmt(float(item["y"])))
        el.set("fill", str(item.get("fill", INK)))
        el.set("font-size", str(int(item.get("size", 14))))
        el.set("font-family", "sans-serif")
        el.set("text-anchor", str(item.get("anchor", "start")))
        el.set("dominant-baseline", "middle")
        el.text = str(item.get("text", ""))
    else:
        raise ValueError(f"unknown drawing op {op}")


def render_svg(circuit: Circuit) -> str:
    """Render ``circuit`` to an SVG document ending with a newline."""
    scene = render_scene(circuit)
    svg = ET.Element("svg")
    svg.set("xmlns", "http://www.w3.org/2000/svg")
    svg.set("width", str(scene["width"]))
    svg.set("height", str(scene["height"]))
    svg.set("viewBox", f"0 0 {scene['width']} {scene['height']}")
    for item in scene["items"]:  # type: ignore[union-attr]
        _add_item(svg, item)  # type: ignore[arg-type]
    body = ET.tostring(svg, encoding="unicode")
    if not body.endswith("\n"):
        body += "\n"
    return body


def sample_path(d: str, steps: int = 12) -> list[tuple[float, float]]:
    """Sample an absolute SVG path of M/L/C/Q/Z commands into points."""
    tokens = _tokenize_path(d)
    pts: list[tuple[float, float]] = []
    cx = cy = 0.0
    start: tuple[float, float] | None = None
    i = 0
    cmd = ""
    while i < len(tokens):
        tok = tokens[i]
        if isinstance(tok, str):
            cmd = tok
            i += 1
            if cmd in ("Z", "z"):
                if start is not None:
                    pts.append(start)
                    cx, cy = start
                continue
            continue
        if cmd in ("M", "m"):
            x, y = float(tokens[i]), float(tokens[i + 1])
            i += 2
            if cmd == "m" and pts:
                x += cx
                y += cy
            cx, cy = x, y
            start = (cx, cy)
            pts.append((cx, cy))
            cmd = "L" if cmd == "M" else "l"
        elif cmd in ("L", "l"):
            x, y = float(tokens[i]), float(tokens[i + 1])
            i += 2
            if cmd == "l":
                x += cx
                y += cy
            cx, cy = x, y
            pts.append((cx, cy))
        elif cmd in ("C", "c"):
            nums = [float(tokens[i + k]) for k in range(6)]
            i += 6
            x1, y1, x2, y2, x, y = nums
            if cmd == "c":
                x1 += cx
                y1 += cy
                x2 += cx
                y2 += cy
                x += cx
                y += cy
            pts.extend(_cubic(cx, cy, x1, y1, x2, y2, x, y, steps))
            cx, cy = x, y
        elif cmd in ("Q", "q"):
            nums = [float(tokens[i + k]) for k in range(4)]
            i += 4
            x1, y1, x, y = nums
            if cmd == "q":
                x1 += cx
                y1 += cy
                x += cx
                y += cy
            pts.extend(_quad(cx, cy, x1, y1, x, y, steps))
            cx, cy = x, y
        else:
            break
    return pts


def _tokenize_path(d: str) -> list[str | float]:
    tokens: list[str | float] = []
    i = 0
    n = len(d)
    while i < n:
        c = d[i]
        if c.isspace() or c == ",":
            i += 1
            continue
        if c.isalpha():
            tokens.append(c)
            i += 1
            continue
        j = i
        if d[j] in "+-":
            j += 1
        dot = False
        while j < n and (d[j].isdigit() or (d[j] == "." and not dot)):
            if d[j] == ".":
                dot = True
            j += 1
        tokens.append(float(d[i:j]))
        i = j
    return tokens


def _cubic(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    x3: float,
    y3: float,
    steps: int,
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for s in range(1, steps + 1):
        t = s / steps
        u = 1.0 - t
        x = u**3 * x0 + 3 * u**2 * t * x1 + 3 * u * t**2 * x2 + t**3 * x3
        y = u**3 * y0 + 3 * u**2 * t * y1 + 3 * u * t**2 * y2 + t**3 * y3
        out.append((x, y))
    return out


def _quad(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    steps: int,
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for s in range(1, steps + 1):
        t = s / steps
        u = 1.0 - t
        x = u**2 * x0 + 2 * u * t * x1 + t**2 * x2
        y = u**2 * y0 + 2 * u * t * y1 + t**2 * y2
        out.append((x, y))
    return out
