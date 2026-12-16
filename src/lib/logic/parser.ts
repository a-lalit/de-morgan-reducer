// Recursive-descent parser for ASCII, Verilog-style, and overbar notation.
import { flatten, type Expr, type VarMode } from "./expr.ts";

export class ParseError extends Error {
  readonly position: number;
  readonly input: string;

  constructor(message: string, position: number, input: string) {
    super(message);
    this.name = "ParseError";
    this.position = position;
    this.input = input;
  }
}

export function caretView(input: string, position: number, message: string): string {
  const pos = Math.max(0, Math.min(position, input.length));
  const lineStart = input.lastIndexOf("\n", Math.max(0, pos - 1)) + 1;
  let lineEnd = input.indexOf("\n", pos);
  if (lineEnd < 0) lineEnd = input.length;
  const line = input.slice(lineStart, lineEnd);
  const col = pos - lineStart;
  return `${message}\n${line}\n${" ".repeat(col)}^`;
}

type Tok =
  | { k: "not" }
  | { k: "and" }
  | { k: "or" }
  | { k: "lp" }
  | { k: "rp" }
  | { k: "var"; name: string }
  | { k: "const"; value: 0 | 1 }
  | { k: "tick" }
  | { k: "eof" };

type Spanned = { tok: Tok; pos: number };

function isLetter(c: string): boolean {
  return (c >= "A" && c <= "Z") || (c >= "a" && c <= "z");
}

function isDigit(c: string): boolean {
  return c >= "0" && c <= "9";
}

function lex(input: string, mode: VarMode): Spanned[] {
  const out: Spanned[] = [];
  const n = input.length;
  let i = 0;
  const err = (message: string, pos: number): never => {
    throw new ParseError(message, pos, input);
  };

  while (i < n) {
    const c = input[i]!;
    if (c === " " || c === "\t" || c === "\n" || c === "\r") {
      i += 1;
      continue;
    }
    const pos = i;
    if (c === "(") {
      out.push({ tok: { k: "lp" }, pos });
      i += 1;
      continue;
    }
    if (c === ")") {
      out.push({ tok: { k: "rp" }, pos });
      i += 1;
      continue;
    }
    if (c === "!" || c === "~" || c === "¬") {
      out.push({ tok: { k: "not" }, pos });
      i += 1;
      continue;
    }
    if (c === "'" || c === "′") {
      out.push({ tok: { k: "tick" }, pos });
      i += 1;
      continue;
    }
    if (c === "&") {
      if (input[i + 1] === "&") i += 1;
      out.push({ tok: { k: "and" }, pos });
      i += 1;
      continue;
    }
    if (c === "|") {
      if (input[i + 1] === "|") i += 1;
      out.push({ tok: { k: "or" }, pos });
      i += 1;
      continue;
    }
    if (c === "+") {
      out.push({ tok: { k: "or" }, pos });
      i += 1;
      continue;
    }
    if (c === "*" || c === "." || c === "·" || c === "⋅" || c === "∙") {
      out.push({ tok: { k: "and" }, pos });
      i += 1;
      continue;
    }
    if (isDigit(c)) {
      const q = input[i + 1];
      const b = input[i + 2];
      const bit = input[i + 3];
      if (c === "1" && (q === "'" || q === "′") && (b === "b" || b === "B")) {
        if (bit === "0" || bit === "1") {
          out.push({ tok: { k: "const", value: bit === "1" ? 1 : 0 }, pos });
          i += 4;
          continue;
        }
        err("expected 0 or 1 after 1'b", i + 3 >= n ? n : i + 3);
      }
      if (c === "0" || c === "1") {
        out.push({ tok: { k: "const", value: c === "1" ? 1 : 0 }, pos });
        i += 1;
        continue;
      }
      err("constants other than 0 and 1", pos);
    }
    if (mode === "single") {
      if (isLetter(c)) {
        out.push({ tok: { k: "var", name: c }, pos });
        i += 1;
        continue;
      }
    } else if (isLetter(c) || c === "_") {
      let j = i + 1;
      while (j < n) {
        const d = input[j]!;
        if (isLetter(d) || isDigit(d) || d === "_") j += 1;
        else break;
      }
      out.push({ tok: { k: "var", name: input.slice(i, j) }, pos });
      i = j;
      continue;
    }
    if (c === "^") err("unknown character '^' (XOR is not supported in v1)", pos);
    err(`unknown character '${c}'`, pos);
  }
  out.push({ tok: { k: "eof" }, pos: n });
  return out;
}

function startsFactor(t: Tok): boolean {
  return t.k === "var" || t.k === "const" || t.k === "lp" || t.k === "not";
}

export function parse(input: string, mode: VarMode = "single"): Expr {
  if (input.trim() === "") throw new ParseError("empty input", 0, input);
  const toks = lex(input, mode);
  let p = 0;
  const peek = () => toks[p]!.tok;
  const at = () => toks[p]!.pos;
  const fail = (message: string): never => {
    throw new ParseError(message, at(), input);
  };

  function parseOr(): Expr {
    const args = [parseAnd()];
    while (peek().k === "or") {
      p += 1;
      if (!startsFactor(peek())) fail("missing operand");
      args.push(parseAnd());
    }
    if (args.length === 1) return args[0]!;
    return { t: "or", args };
  }

  function parseAnd(): Expr {
    const args = [parseUnary()];
    for (;;) {
      const t = peek();
      if (t.k === "and") {
        p += 1;
        if (!startsFactor(peek())) fail("missing operand");
        args.push(parseUnary());
        continue;
      }
      if (startsFactor(t)) {
        args.push(parseUnary());
        continue;
      }
      break;
    }
    if (args.length === 1) return args[0]!;
    return { t: "and", args };
  }

  function parseUnary(): Expr {
    if (peek().k === "not") {
      p += 1;
      if (!startsFactor(peek())) fail("missing operand");
      return { t: "not", expr: parseUnary() };
    }
    let e = parsePrimary();
    while (peek().k === "tick") {
      p += 1;
      e = { t: "not", expr: e };
    }
    return e;
  }

  function parsePrimary(): Expr {
    const t = peek();
    if (t.k === "var") {
      p += 1;
      return { t: "var", name: t.name };
    }
    if (t.k === "const") {
      p += 1;
      return { t: "const", value: t.value };
    }
    if (t.k === "lp") {
      const open = at();
      p += 1;
      if (peek().k === "rp") fail("missing operand");
      const e = parseOr();
      if (peek().k !== "rp") throw new ParseError("unbalanced bracket", peek().k === "eof" ? open : at(), input);
      p += 1;
      return e;
    }
    if (t.k === "rp") return fail("unbalanced bracket");
    if (t.k === "eof") return fail("missing operand");
    return fail("missing operand");
  }

  const expr = parseOr();
  if (peek().k === "rp") fail("unbalanced bracket");
  if (peek().k !== "eof") fail("missing operand");
  return flatten(expr);
}
