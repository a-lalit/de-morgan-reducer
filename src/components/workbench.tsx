// Laboratory page: equation, De Morgan steps, fitted schematic, and netlist exports.
import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  Minus,
  Plus,
  Table2,
} from "lucide-react";
import { run, type RunResult, type Style, type VarMode } from "@/lib/logic";
import { cn } from "@/lib/utils";

const EXAMPLES: { label: string; expr: string }[] = [
  { label: "Worked example", expr: "!(A&B | !C)" },
  { label: "Overbar style", expr: "(AB + C')'" },
  { label: "Verilog style", expr: "!(A && B || !C)" },
  { label: "NOT over AND", expr: "(AB)'" },
  { label: "NOT over OR", expr: "(A+B)'" },
  { label: "Nested", expr: "!((A&B)|(C&D))" },
  { label: "Double negation", expr: "!!(A|B)" },
  { label: "Needs minimizer", expr: "(A&B)|(A&!B)|(!A&B)" },
  { label: "XOR shape", expr: "(A&!B)|(!A&B)" },
  { label: "Tautology", expr: "A | !A" },
  { label: "Constants", expr: "!(0|1)" },
];

const TABS = [
  { id: "verilog", label: "Verilog" },
  { id: "json", label: "JSON" },
  { id: "dot", label: "DOT" },
  { id: "table", label: "Table" },
] as const;

type TabId = (typeof TABS)[number]["id"];

type Opts = {
  draft: string;
  mode: VarMode;
  style: Style;
  minimizeOn: boolean;
  nnfCircuit: boolean;
};

const INITIAL: Opts = {
  draft: "!(A&B | !C)",
  mode: "single",
  style: "ascii",
  minimizeOn: false,
  nnfCircuit: false,
};

function execute(opts: Opts): RunResult {
  return run(opts.draft, {
    mode: opts.mode,
    style: opts.style,
    minimize: opts.minimizeOn,
    nnfCircuit: opts.nnfCircuit,
  });
}

function download(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

function svgBox(svg: string): { w: number; h: number } {
  const width = Number(svg.match(/width="(\d+(?:\.\d+)?)"/)?.[1] ?? 640);
  const height = Number(svg.match(/height="(\d+(?:\.\d+)?)"/)?.[1] ?? 360);
  return { w: width, h: height };
}

export function Workbench() {
  const [opts, setOpts] = useState<Opts>(INITIAL);
  const [ran, setRan] = useState<Opts>(INITIAL);
  const [result, setResult] = useState<RunResult>(() => execute(INITIAL));
  const [tab, setTab] = useState<TabId>("verilog");
  const [copied, setCopied] = useState<string | null>(null);
  const dirty = opts.draft !== ran.draft;

  function apply(patch: Partial<Opts>) {
    const next = { ...opts, ...patch };
    setOpts(next);
    setRan(next);
    setResult(execute(next));
  }

  async function copyText(key: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(key);
      window.setTimeout(() => setCopied((cur) => (cur === key ? null : cur)), 1400);
    } catch {
      setCopied(null);
    }
  }

  const inlineSvg = result.ok ? result.svg.replace(/^\s*<\?xml[^>]*>\s*/, "") : "";
  const box = useMemo(() => (result.ok ? svgBox(result.svg) : { w: 1, h: 1 }), [result]);

  return (
    <div className="min-h-screen bg-bg text-fg">
      <header className="border-b border-border">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 md:px-8">
          <GateMark />
          <div className="min-w-0">
            <p className="font-mono text-xs tracking-widest text-accent">BOOLEAN LABORATORY</p>
            <h1 className="truncate text-xl font-semibold tracking-tight md:text-2xl">De Morgan reducer</h1>
          </div>
        </div>
      </header>

      <main className="mx-auto flex min-w-0 max-w-6xl flex-col gap-4 px-4 py-4 pb-24 md:px-8">
        <p className="hidden max-w-3xl text-sm leading-relaxed text-muted sm:block">
          Push negations inward one rule at a time, then read the gate circuit. Minimize only if you ask for a
          sum-of-products cover.
        </p>

        <section className="rounded-lg border border-border bg-surface p-4 md:p-5">
          <div className="flex flex-col gap-3">
            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between gap-3">
                <label htmlFor="equation" className="font-mono text-xs tracking-widest text-faint">
                  EQUATION{dirty ? " · edited" : ""}
                </label>
                <button
                  type="button"
                  onClick={() => apply({})}
                  className={cn(
                    "min-h-11 rounded-md px-5 text-sm font-semibold",
                    dirty ? "bg-accent text-bg" : "border border-border bg-surface-2 text-fg",
                  )}
                >
                  {dirty ? "Reduce" : "Reduced"}
                </button>
              </div>
              <textarea
                id="equation"
                value={opts.draft}
                spellCheck={false}
                autoCapitalize="off"
                autoCorrect="off"
                rows={1}
                onChange={(event) => setOpts({ ...opts, draft: event.target.value })}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    apply({});
                  }
                }}
                className="min-h-11 w-full resize-y rounded-md border border-border bg-bg px-3 py-2 font-mono text-base leading-relaxed text-fg outline-none focus-visible:border-accent"
              />
            </div>

            <div className="flex flex-row flex-wrap items-end gap-3">
              <Segment
                label="Names"
                value={opts.mode}
                options={[
                  { value: "single", label: "Single letter" },
                  { value: "multi", label: "Multi letter" },
                ]}
                onChange={(mode) => apply({ mode })}
              />
              <Segment
                label="Print"
                value={opts.style}
                options={[
                  { value: "ascii", label: "ASCII" },
                  { value: "verilog", label: "Verilog" },
                  { value: "overbar", label: "Overbar" },
                ]}
                onChange={(style) => apply({ style })}
              />
              <label className="flex min-h-11 items-center gap-2 rounded-md border border-border px-3 text-sm">
                <input
                  type="checkbox"
                  checked={opts.minimizeOn}
                  onChange={(event) => apply({ minimizeOn: event.target.checked })}
                  className="size-4 accent-accent"
                />
                Minimize
              </label>
              {opts.minimizeOn ? (
                <label className="flex min-h-11 items-center gap-2 rounded-md border border-border px-3 text-sm">
                  <input
                    type="checkbox"
                    checked={opts.nnfCircuit}
                    onChange={(event) => apply({ nnfCircuit: event.target.checked })}
                    className="size-4 accent-accent"
                  />
                  Circuit from NNF
                </label>
              ) : null}
              <label className="flex min-w-40 flex-1 flex-col">
                <span className="sr-only">Examples</span>
                <select
                  aria-label="Examples"
                  className="min-h-11 rounded-md border border-border bg-surface-2 px-3 text-sm text-fg"
                  defaultValue=""
                  onChange={(event) => {
                    const expr = event.target.value;
                    event.target.value = "";
                    if (expr) apply({ draft: expr });
                  }}
                >
                  <option value="">Load an example</option>
                  {EXAMPLES.map((example) => (
                    <option key={example.expr} value={example.expr}>
                      {example.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <p className="text-xs text-faint">
              Enter reduces. Shift+Enter adds a line.
              {opts.mode === "multi" ? " AB is one name here — write A B or A&B for AND." : ""}
            </p>
          </div>
        </section>

        {result.ok ? (
          <>
            <section className="flex flex-col gap-3">
              <div className="flex flex-col gap-2 md:flex-row md:items-end md:justify-between">
                <div className="min-w-0">
                  <p className="font-mono text-xs tracking-widest text-faint">NEGATION NORMAL FORM</p>
                  <p className="break-words font-mono text-lg leading-relaxed text-fg md:text-xl">{result.nnf}</p>
                </div>
                <p
                  role="status"
                  className={cn(
                    "inline-flex items-center gap-2 text-sm",
                    result.verification.status === "pass" ? "text-accent" : "text-muted",
                  )}
                >
                  {result.verification.status === "pass" ? (
                    <Check className="size-4 shrink-0" aria-hidden="true" />
                  ) : (
                    <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
                  )}
                  <span>{result.verification.message}</span>
                </p>
              </div>
              {result.minimizeError ? (
                <p className="rounded-md border border-danger bg-danger-dim px-3 py-2 text-sm text-danger">
                  {result.minimizeError}
                </p>
              ) : null}
              {result.minimized ? (
                <p className="text-sm text-muted">
                  <span className="font-mono text-xs tracking-widest text-faint">QUINE–MCCLUSKEY </span>
                  <span className="font-mono text-fg">{result.minimized}</span>
                  <span className="text-faint">
                    {" "}
                    · circuit uses {result.circuitFrom === "minimized" ? "the cover" : "the NNF form"}
                  </span>
                </p>
              ) : null}
            </section>

            <div className="grid items-start gap-4 lg:grid-cols-2">
              <section className="order-2 overflow-hidden rounded-lg border border-border bg-surface lg:order-1">
                <h2 className="border-b border-border px-4 py-3 font-mono text-xs tracking-widest text-faint">
                  DE MORGAN STEPS
                </h2>
                <ol className="flex flex-col divide-y divide-border">
                  {result.steps.length === 0 ? (
                    <li className="p-4 text-sm text-muted">
                      Already in negation normal form. No De Morgan rule applies.
                    </li>
                  ) : (
                    result.steps.map((step) => (
                      <li key={step.number} className="grid grid-cols-[2.5rem_1fr] gap-3 p-4">
                        <span className="font-mono text-sm text-faint">{step.number}</span>
                        <div className="min-w-0">
                          <p className="font-mono text-xs tracking-wide text-accent">
                            {step.rule}, {step.ruleName}
                          </p>
                          <p className="mt-1 break-words font-mono text-sm leading-relaxed text-fg md:text-base">
                            {step.expression}
                          </p>
                          {step.before !== step.expression ? (
                            <p className="mt-1 break-words font-mono text-xs leading-relaxed text-muted">
                              {step.before} → {step.after}
                            </p>
                          ) : null}
                        </div>
                      </li>
                    ))
                  )}
                </ol>
                {result.table && result.variables.length <= 4 ? (
                  <div className="border-t border-border p-4">
                    <TruthTable table={result.table} />
                  </div>
                ) : null}
              </section>

              <section className="order-1 overflow-hidden rounded-lg border border-border bg-surface lg:order-2">
                <Schematic
                  svg={inlineSvg}
                  box={box}
                  caption={`${
                    result.circuit.inputs.length ? result.circuit.inputs.join(", ") : "no inputs"
                  } · ${result.circuit.gates.length} gate${result.circuit.gates.length === 1 ? "" : "s"} · ${result.circuit.outputs[0]}`}
                />
              </section>
            </div>

            <div className="flex flex-col gap-3">
              <div className="flex flex-wrap gap-2">
                <SaveButton label="SVG" onClick={() => download("circuit.svg", result.svg, "image/svg+xml")} />
                <SaveButton label="Verilog" onClick={() => download("circuit.v", result.verilog, "text/plain")} />
                <SaveButton label="JSON" onClick={() => download("circuit.json", result.jsonText, "application/json")} />
                <SaveButton label="DOT" onClick={() => download("circuit.dot", result.dot, "text/vnd.graphviz")} />
              </div>
              <div className="flex gap-1 overflow-x-auto" role="tablist" aria-label="Netlist">
                {TABS.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    id={`tab-${item.id}`}
                    aria-selected={tab === item.id}
                    aria-controls={`panel-${item.id}`}
                    onClick={() => setTab(item.id)}
                    className={cn(
                      "min-h-11 shrink-0 rounded-md px-3 text-sm",
                      tab === item.id ? "bg-accent-dim text-accent" : "text-muted",
                    )}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
              <div
                role="tabpanel"
                id={`panel-${tab}`}
                aria-labelledby={`tab-${tab}`}
                className="min-w-0 rounded-lg border border-border bg-surface"
              >
                {tab === "verilog" ? (
                  <CodeBlock
                    text={result.verilog}
                    copied={copied === "v"}
                    onCopy={() => void copyText("v", result.verilog)}
                  />
                ) : null}
                {tab === "json" ? (
                  <CodeBlock
                    text={result.jsonText}
                    copied={copied === "j"}
                    onCopy={() => void copyText("j", result.jsonText)}
                  />
                ) : null}
                {tab === "dot" ? (
                  <CodeBlock text={result.dot} copied={copied === "d"} onCopy={() => void copyText("d", result.dot)} />
                ) : null}
                {tab === "table" ? (
                  <div className="p-4">
                    {result.table ? (
                      <TruthTable table={result.table} tall />
                    ) : (
                      <p className="flex items-start gap-2 text-sm text-muted">
                        <Table2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                        The drawn table stops at 6 variables. Exhaustive checking still runs up to 14, then it is
                        skipped in the open.
                      </p>
                    )}
                  </div>
                ) : null}
              </div>
            </div>
          </>
        ) : (
          <section role="alert" className="rounded-lg border border-danger bg-danger-dim p-4">
            <p className="text-sm font-medium text-danger">Cannot parse that equation</p>
            <pre className="mt-3 overflow-x-auto font-mono text-sm leading-relaxed whitespace-pre text-fg">
              {result.caret}
            </pre>
          </section>
        )}

        <details className="text-sm text-muted">
          <summary className="min-h-11 cursor-pointer py-2 text-fg">Input syntax</summary>
          <ul className="flex flex-col gap-1 pb-2 leading-relaxed">
            <li>NOT, prefix: ! ~ ¬. NOT, postfix: ' after a name or a closing bracket.</li>
            <li>AND: & && . * · or two factors written together. OR: | || +.</li>
            <li>Constants: 0, 1, 1'b0, 1'b1. Parentheses change grouping. NOT binds tightest, then AND, then OR.</li>
            <li>The reducer does not apply absorption or A+0. Turn on Minimize for a sum-of-products cover.</li>
          </ul>
        </details>
      </main>
    </div>
  );
}

function Segment<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <div className="flex flex-col gap-1">
      <span className="font-mono text-xs tracking-widest text-faint">{label}</span>
      <div className="flex rounded-md border border-border p-1" role="group" aria-label={label}>
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={value === option.value}
            onClick={() => onChange(option.value)}
            className={cn(
              "min-h-11 rounded-sm px-3 text-sm",
              value === option.value ? "bg-accent-dim text-accent" : "text-muted",
            )}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function SaveButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex min-h-11 items-center gap-2 rounded-md border border-border px-3 text-sm text-fg"
    >
      <Download className="size-4 text-muted" aria-hidden="true" />
      {label}
    </button>
  );
}

function CodeBlock({ text, copied, onCopy }: { text: string; copied: boolean; onCopy: () => void }) {
  return (
    <div className="relative">
      <button
        type="button"
        onClick={onCopy}
        className="absolute top-3 right-3 inline-flex min-h-11 items-center gap-2 rounded-md border border-border bg-surface px-3 text-xs text-muted"
      >
        <Copy className="size-3.5" aria-hidden="true" />
        {copied ? "Copied" : "Copy"}
      </button>
      <pre className="overflow-x-auto p-4 pr-28 font-mono text-sm leading-relaxed text-fg">{text}</pre>
    </div>
  );
}

function Schematic({
  svg,
  box,
  caption,
}: {
  svg: string;
  box: { w: number; h: number };
  caption: string;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const [user, setUser] = useState(1);
  const [fit, setFit] = useState(1);

  useEffect(() => {
    const el = frame.current;
    if (!el) return;
    const measure = () => {
      const width = el.clientWidth;
      if (width > 0 && box.w > 0) setFit(Math.min(1, width / box.w));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [box.w]);

  const zoom = Math.min(2.4, Math.max(0.35, fit * user));

  return (
    <div className="flex flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-border px-3 py-2">
        <p className="min-w-0 truncate text-xs text-muted">{caption}</p>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            aria-label="Zoom out"
            onClick={() => setUser((value) => Math.max(0.4, Math.round((value - 0.15) * 100) / 100))}
            className="flex size-11 items-center justify-center rounded-md border border-border text-fg"
          >
            <Minus className="size-4" aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label="Fit schematic"
            onClick={() => setUser(1)}
            className="min-h-11 rounded-md px-2 font-mono text-xs text-muted"
          >
            {Math.round(zoom * 100)}%
          </button>
          <button
            type="button"
            aria-label="Zoom in"
            onClick={() => setUser((value) => Math.min(3, Math.round((value + 0.15) * 100) / 100))}
            className="flex size-11 items-center justify-center rounded-md border border-border text-fg"
          >
            <Plus className="size-4" aria-hidden="true" />
          </button>
        </div>
      </div>
      <div ref={frame} className="max-h-96 overflow-auto bg-paper">
        <div style={{ width: box.w * zoom, height: box.h * zoom }}>
          <div
            style={{ width: box.w, height: box.h, transform: `scale(${zoom})`, transformOrigin: "top left" }}
            dangerouslySetInnerHTML={{ __html: svg }}
          />
        </div>
      </div>
    </div>
  );
}

function TruthTable({
  table,
  tall = false,
}: {
  table: { headers: string[]; rows: number[][] };
  tall?: boolean;
}) {
  return (
    <div className={tall ? "max-h-96 overflow-auto" : "overflow-x-auto"}>
      <table className="w-full border-collapse font-mono text-sm">
        <thead>
          <tr className="text-left text-faint">
            {table.headers.map((header) => (
              <th key={header} className="sticky top-0 bg-surface px-2 py-2 font-medium">
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, index) => (
            <tr key={index} className={index % 2 === 0 ? "bg-surface-2" : undefined}>
              {row.map((bit, cell) => {
                const header = table.headers[cell];
                const hot = header === "F" || header === "min";
                return (
                  <td key={cell} className={cn("px-2 py-1.5", hot ? "text-accent" : "text-fg")}>
                    {bit}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function GateMark() {
  return (
    <svg viewBox="0 0 36 36" className="size-10 shrink-0 text-accent" aria-hidden="true">
      <rect x="1" y="1" width="34" height="34" rx="8" fill="currentColor" opacity="0.12" />
      <path
        d="M8 10h9.2a8 8 0 0 1 0 16H8V10z"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
      />
    </svg>
  );
}
