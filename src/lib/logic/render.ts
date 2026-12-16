// Pure SVG schematic: columns by logic level, orthogonal wires, standard gate shapes.
import type { Circuit, GateType } from "./circuit.ts";

const PAPER = "#f3f0e8";
const INK = "#1c1915";
const ACCENT = "#0f6e62";
const FAINT = "#5c564e";
const FILL = "#f7f5f0";
const GRID = "#e4dfd4";

type Kind = GateType | "in" | "out";

type SNode = {
  key: string;
  kind: Kind;
  label: string;
  caption: string;
  level: number;
  order: number;
  x: number;
  y: number;
  w: number;
  h: number;
  preds: string[];
};

type Wire = { points: [number, number][]; src: string };

const AMP = String.fromCharCode(38);

function esc(s: string): string {
  return s
    .replaceAll(AMP, `${AMP}amp;`)
    .replaceAll("<", `${AMP}lt;`)
    .replaceAll(">", `${AMP}gt;`)
    .replaceAll('"', `${AMP}quot;`);
}

function sizeFor(kind: Kind, fanin: number, label: string): { w: number; h: number } {
  if (kind === "in" || kind === "out") {
    return { w: Math.max(22, label.length * 8.4 + 10), h: 22 };
  }
  if (kind === "NOT") return { w: 50, h: 40 };
  if (kind === "BUF") return { w: 46, h: 40 };
  if (kind === "TIE0" || kind === "TIE1") return { w: 36, h: 32 };
  const h = Math.max(48, 20 + Math.max(fanin - 1, 1) * 16);
  if (kind === "AND") return { w: Math.round(28 + h / 2), h };
  return { w: 72, h };
}

function andPath(x: number, y: number, w: number, h: number): string {
  const r = h / 2;
  const flat = x + (w - r);
  return `M ${x} ${y} H ${flat} A ${r} ${r} 0 0 1 ${flat} ${y + h} H ${x} Z`;
}

function orPath(x: number, y: number, w: number, h: number): string {
  const neck = x + w * 0.3;
  return [
    `M ${neck} ${y}`,
    `C ${x + w * 0.58} ${y}, ${x + w * 0.8} ${y + h * 0.16}, ${x + w} ${y + h / 2}`,
    `C ${x + w * 0.8} ${y + h * 0.84}, ${x + w * 0.58} ${y + h}, ${neck} ${y + h}`,
    `C ${x + w * 0.02} ${y + h * 0.74}, ${x + w * 0.02} ${y + h * 0.26}, ${neck} ${y}`,
    "Z",
  ].join(" ");
}

function triPath(x: number, y: number, w: number, h: number): string {
  return `M ${x} ${y} L ${x} ${y + h} L ${x + w} ${y + h / 2} Z`;
}

function layout(circuit: Circuit): { nodes: SNode[]; wires: Wire[]; width: number; height: number } {
  const driver = new Map<string, string>();
  for (const name of circuit.inputs) driver.set(name, `in:${name}`);
  for (const g of circuit.gates) driver.set(g.output, `g:${g.id}`);

  const nodes: SNode[] = [];
  for (const name of circuit.inputs) {
    const sz = sizeFor("in", 0, name);
    nodes.push({
      key: `in:${name}`,
      kind: "in",
      label: name,
      caption: "",
      level: 0,
      order: nodes.length,
      x: 0,
      y: 0,
      w: sz.w,
      h: sz.h,
      preds: [],
    });
  }

  const levelOf = new Map<string, number>();
  for (const n of nodes) levelOf.set(n.key, 0);

  circuit.gates.forEach((g, index) => {
    const preds = g.inputs.map((net) => {
      const key = driver.get(net);
      if (!key) throw new Error(`undriven net ${net}`);
      return key;
    });
    let level = 0;
    if (preds.length === 0) level = 0;
    else level = Math.max(...preds.map((p) => (levelOf.get(p) ?? 0) + 1));
    const key = `g:${g.id}`;
    levelOf.set(key, level);
    const sz = sizeFor(g.type, g.inputs.length, g.id);
    nodes.push({
      key,
      kind: g.type,
      label: g.type === "TIE0" ? "0" : g.type === "TIE1" ? "1" : g.type,
      caption: g.id,
      level,
      order: index,
      x: 0,
      y: 0,
      w: sz.w,
      h: sz.h,
      preds,
    });
  });

  const outName = circuit.outputs[0] ?? "F";
  const outPred = driver.get(outName);
  const maxLevel = Math.max(0, ...[...levelOf.values()]);
  const outLevel = maxLevel + 1;
  const outSz = sizeFor("out", 1, outName);
  const outKey = `out:${outName}`;
  nodes.push({
    key: outKey,
    kind: "out",
    label: outName,
    caption: "",
    level: outLevel,
    order: 0,
    x: 0,
    y: 0,
    w: outSz.w,
    h: outSz.h,
    preds: outPred ? [outPred] : [],
  });

  const byKey = new Map(nodes.map((n) => [n.key, n]));
  const succs = new Map<string, string[]>();
  for (const n of nodes) succs.set(n.key, []);
  for (const n of nodes) for (const p of n.preds) succs.get(p)?.push(n.key);

  const maxLv = outLevel;
  const assignY = () => {
    for (let lv = 0; lv <= maxLv; lv += 1) {
      const group = nodes.filter((n) => n.level === lv).sort((a, b) => a.order - b.order);
      let y = 0;
      for (const n of group) {
        n.y = y;
        y += n.h + 18;
      }
    }
  };
  const center = (n: SNode) => n.y + n.h / 2;
  const bary = (keys: string[]) => {
    if (!keys.length) return Number.POSITIVE_INFINITY;
    return keys.reduce((s, k) => s + center(byKey.get(k)!), 0) / keys.length;
  };

  assignY();
  for (let iter = 0; iter < 4; iter += 1) {
    for (let lv = 1; lv <= maxLv; lv += 1) {
      const group = nodes.filter((n) => n.level === lv);
      group.sort((a, b) => bary(a.preds) - bary(b.preds) || a.order - b.order);
      group.forEach((n, i) => {
        n.order = i;
      });
    }
    assignY();
    for (let lv = maxLv - 1; lv >= 0; lv -= 1) {
      const group = nodes.filter((n) => n.level === lv);
      group.sort((a, b) => bary(succs.get(a.key) ?? []) - bary(succs.get(b.key) ?? []) || a.order - b.order);
      group.forEach((n, i) => {
        n.order = i;
      });
    }
    assignY();
  }

  const PAD_X = 24;
  const TITLE = 34;
  let x = PAD_X;
  for (let lv = 0; lv <= maxLv; lv += 1) {
    const group = nodes.filter((n) => n.level === lv);
    const colW = Math.max(36, ...group.map((n) => n.w));
    for (const n of group) {
      n.x = x + (n.kind === "in" ? colW - n.w : 0);
      n.y += TITLE;
    }
    x += colW + 46;
  }
  const width = Math.max(x + 12, 220);
  let bodyBottom = TITLE;
  for (const n of nodes) bodyBottom = Math.max(bodyBottom, n.y + n.h + 22);

  const pinIn = (n: SNode, index: number, count: number) => {
    const inset = n.kind === "OR" ? n.w * 0.22 : 0;
    if (count <= 1) return { x: n.x + inset, y: n.y + n.h / 2 };
    const margin = 11;
    const usable = n.h - margin * 2;
    return { x: n.x + inset, y: n.y + margin + (usable * index) / (count - 1) };
  };
  const pinOut = (n: SNode) => ({ x: n.x + n.w, y: n.y + n.h / 2 });

  const wires: Wire[] = [];
  let track = 0;
  for (const n of nodes) {
    n.preds.forEach((pk, i) => {
      const src = byKey.get(pk);
      if (!src) return;
      const a = pinOut(src);
      const b = pinIn(n, i, n.preds.length);
      let points: [number, number][];
      if (n.level === src.level + 1 && Math.abs(a.y - b.y) < 0.8) {
        points = [
          [a.x, a.y],
          [b.x, b.y],
        ];
      } else if (n.level === src.level + 1) {
        const lane = i % 6;
        const mx = Math.min(a.x + 16 + lane * 8, b.x - 10);
        points = [
          [a.x, a.y],
          [mx, a.y],
          [mx, b.y],
          [b.x, b.y],
        ];
      } else {
        const ty = bodyBottom + 16 + track * 14;
        track += 1;
        points = [
          [a.x, a.y],
          [a.x + 12, a.y],
          [a.x + 12, ty],
          [b.x - 12, ty],
          [b.x - 12, b.y],
          [b.x, b.y],
        ];
      }
      wires.push({ points, src: src.key });
    });
  }

  const height = bodyBottom + 16 + track * 14 + 28;
  return { nodes, wires, width: Math.ceil(width), height: Math.ceil(height) };
}

function fanout(wires: Wire[]): Map<string, number> {
  const m = new Map<string, number>();
  for (const w of wires) m.set(w.src, (m.get(w.src) ?? 0) + 1);
  return m;
}

export function renderSvg(circuit: Circuit): string {
  const scene = layout(circuit);
  const fans = fanout(scene.wires);
  const parts: string[] = [];
  const budget = Math.max(40, scene.width - 48);
  let shown = circuit.expression;
  if (shown.length * 7.2 > budget) {
    const keep = Math.max(4, Math.floor(budget / 7.2) - 1);
    shown = `${shown.slice(0, keep)}…`;
  }
  parts.push(
    `<?xml version="1.0" encoding="UTF-8"?>`,
    `<svg xmlns="http://www.w3.org/2000/svg" width="${scene.width}" height="${scene.height}" viewBox="0 0 ${scene.width} ${scene.height}" role="img">`,
    `<title>${esc(circuit.expression)}</title>`,
    `<rect width="100%" height="100%" fill="${PAPER}"/>`,
    `<rect x="0.5" y="0.5" width="${scene.width - 1}" height="${scene.height - 1}" fill="none" stroke="${GRID}"/>`,
    `<text x="24" y="22" fill="${INK}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="13">${esc(shown)}</text>`,
  );

  for (const w of scene.wires) {
    const d = w.points.map((p, i) => `${i === 0 ? "M" : "L"} ${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" ");
    parts.push(
      `<path d="${d}" fill="none" stroke="${INK}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="square"/>`,
    );
  }

  for (const n of scene.nodes) {
    if ((fans.get(n.key) ?? 0) >= 2) {
      const x = n.x + n.w;
      const y = n.y + n.h / 2;
      parts.push(`<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3.2" fill="${ACCENT}"/>`);
    }
    if (n.kind === "in") {
      parts.push(
        `<text x="${(n.x + n.w - 6).toFixed(1)}" y="${(n.y + n.h / 2).toFixed(1)}" text-anchor="end" dominant-baseline="middle" fill="${INK}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="14">${esc(n.label)}</text>`,
      );
      continue;
    }
    if (n.kind === "out") {
      parts.push(
        `<text x="${(n.x + 8).toFixed(1)}" y="${(n.y + n.h / 2).toFixed(1)}" text-anchor="start" dominant-baseline="middle" fill="${ACCENT}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="14" font-weight="600">${esc(n.label)}</text>`,
      );
      continue;
    }
    if (n.kind === "AND") {
      parts.push(`<path d="${andPath(n.x, n.y, n.w, n.h)}" fill="${FILL}" stroke="${INK}" stroke-width="1.8" stroke-linejoin="round"/>`);
    } else if (n.kind === "OR") {
      parts.push(`<path d="${orPath(n.x, n.y, n.w, n.h)}" fill="${FILL}" stroke="${INK}" stroke-width="1.8" stroke-linejoin="round"/>`);
    } else if (n.kind === "NOT") {
      const r = 5.5;
      const tw = n.w - r * 2;
      parts.push(`<path d="${triPath(n.x, n.y, tw, n.h)}" fill="${FILL}" stroke="${INK}" stroke-width="1.8" stroke-linejoin="round"/>`);
      parts.push(
        `<circle cx="${(n.x + tw + r).toFixed(1)}" cy="${(n.y + n.h / 2).toFixed(1)}" r="${r}" fill="${FILL}" stroke="${ACCENT}" stroke-width="1.8"/>`,
      );
    } else if (n.kind === "BUF") {
      parts.push(`<path d="${triPath(n.x, n.y, n.w, n.h)}" fill="${FILL}" stroke="${INK}" stroke-width="1.8" stroke-linejoin="round"/>`);
    } else {
      parts.push(
        `<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="4" fill="${FILL}" stroke="${INK}" stroke-width="1.8"/>`,
      );
      parts.push(
        `<text x="${(n.x + n.w / 2).toFixed(1)}" y="${(n.y + n.h / 2).toFixed(1)}" text-anchor="middle" dominant-baseline="middle" fill="${INK}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="13">${esc(n.label)}</text>`,
      );
    }
    if (n.caption) {
      parts.push(
        `<text x="${(n.x + n.w / 2).toFixed(1)}" y="${(n.y + n.h + 13).toFixed(1)}" text-anchor="middle" fill="${FAINT}" font-family="IBM Plex Mono, ui-monospace, monospace" font-size="10">${esc(n.caption)}</text>`,
      );
    }
  }

  parts.push(`</svg>`);
  return parts.join("\n");
}
