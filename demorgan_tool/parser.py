"""Lexer and recursive-descent parser for mixed Boolean notation."""

from __future__ import annotations

from demorgan_tool.expr import And, Const, Expr, Not, Or, Var, flatten

_PREFIX = set("!~\u00ac")
_POSTFIX = set("'\u2032")
_AND_ONE = set(".*\u00b7\u22c5\u2219")
_WS = set(" \t\r\n")


class ParseError(Exception):
    """Syntax error at a 0-based character position."""

    def __init__(self, message: str, position: int, source: str) -> None:
        super().__init__(message)
        self.message = message
        self.position = position
        self.source = source


def caret_view(source: str, position: int, message: str) -> str:
    """Show ``message``, the offending line, and a caret under ``position``."""
    if position < 0:
        position = 0
    if position > len(source):
        position = len(source)
    line_start = source.rfind("\n", 0, position) + 1
    line_end = source.find("\n", position)
    if line_end == -1:
        line_end = len(source)
    line = source[line_start:line_end]
    col = position - line_start
    return f"{message}\n{line}\n{' ' * col}^"


class _Parser:
    def __init__(self, source: str, mode: str) -> None:
        self.source = source
        self.mode = mode
        self.n = len(source)
        self.i = 0

    def parse(self) -> Expr:
        self._skip()
        if self.i >= self.n:
            raise ParseError("empty input", 0, self.source)
        expr = self._parse_or()
        self._skip()
        if self.i < self.n:
            ch = self.source[self.i]
            if ch == ")":
                raise ParseError("unbalanced bracket", self.i, self.source)
            self._bad_char(self.i, ch)
        return flatten(expr)

    def _skip(self) -> None:
        while self.i < self.n and self.source[self.i] in _WS:
            self.i += 1

    def _parse_or(self) -> Expr:
        args = [self._parse_and()]
        while True:
            self._skip()
            if not self._match_or():
                break
            args.append(self._parse_and())
        if len(args) == 1:
            return args[0]
        return Or(tuple(args))

    def _parse_and(self) -> Expr:
        args = [self._parse_unary()]
        while True:
            self._skip()
            if self._match_and():
                args.append(self._parse_unary())
            elif self._factor_start():
                args.append(self._parse_unary())
            else:
                break
        if len(args) == 1:
            return args[0]
        return And(tuple(args))

    def _parse_unary(self) -> Expr:
        self._skip()
        if self.i >= self.n:
            raise ParseError("missing operand", self.i, self.source)
        ch = self.source[self.i]
        if ch in _PREFIX:
            self.i += 1
            return Not(self._parse_unary())
        return self._parse_postfix()

    def _parse_postfix(self) -> Expr:
        atom = self._parse_atom()
        while True:
            self._skip()
            if self.i < self.n and self.source[self.i] in _POSTFIX:
                self.i += 1
                atom = Not(atom)
            else:
                break
        return atom

    def _parse_atom(self) -> Expr:
        self._skip()
        if self.i >= self.n:
            raise ParseError("missing operand", self.i, self.source)
        ch = self.source[self.i]
        if ch == "(":
            return self._parse_group()
        if ch.isdigit():
            return self._parse_const()
        if self.mode == "multi" and (ch.isalpha() or ch == "_"):
            return self._parse_name()
        if self.mode == "single" and ch.isalpha():
            self.i += 1
            return Var(ch)
        if ch == ")":
            raise ParseError("unbalanced bracket", self.i, self.source)
        if ch in _PREFIX or ch in _POSTFIX or ch in _AND_ONE or ch in "&|+":
            raise ParseError("missing operand", self.i, self.source)
        self._bad_char(self.i, ch)
        raise AssertionError("unreachable")

    def _parse_group(self) -> Expr:
        start = self.i
        self.i += 1
        self._skip()
        if self.i < self.n and self.source[self.i] == ")":
            raise ParseError("missing operand", self.i, self.source)
        inner = self._parse_or()
        self._skip()
        if self.i >= self.n or self.source[self.i] != ")":
            raise ParseError("unbalanced bracket", start, self.source)
        self.i += 1
        return inner

    def _parse_const(self) -> Expr:
        pos = self.i
        ch = self.source[pos]
        if ch not in "01":
            raise ParseError("constants other than 0 and 1", pos, self.source)
        # Verilog 1'b0 / 1'b1 wins over the overbar reading of 1'.
        if (
            ch == "1"
            and pos + 3 < self.n
            and self.source[pos + 1] == "'"
            and self.source[pos + 2] in "bB"
            and self.source[pos + 3] in "01"
        ):
            value = 1 if self.source[pos + 3] == "1" else 0
            self.i = pos + 4
            return Const(value)
        self.i = pos + 1
        return Const(int(ch))

    def _parse_name(self) -> Expr:
        start = self.i
        self.i += 1
        while self.i < self.n and (self.source[self.i].isalnum() or self.source[self.i] == "_"):
            self.i += 1
        return Var(self.source[start:self.i])

    def _match_or(self) -> bool:
        if self.i >= self.n:
            return False
        ch = self.source[self.i]
        if ch == "|":
            self.i += 1
            if self.i < self.n and self.source[self.i] == "|":
                self.i += 1
            return True
        if ch == "+":
            self.i += 1
            return True
        return False

    def _match_and(self) -> bool:
        if self.i >= self.n:
            return False
        ch = self.source[self.i]
        if ch == "&":
            self.i += 1
            if self.i < self.n and self.source[self.i] == "&":
                self.i += 1
            return True
        if ch in _AND_ONE:
            self.i += 1
            return True
        return False

    def _factor_start(self) -> bool:
        if self.i >= self.n:
            return False
        ch = self.source[self.i]
        if ch in _PREFIX or ch == "(" or ch.isdigit() or ch.isalpha():
            return True
        if self.mode == "multi" and ch == "_":
            return True
        return False

    def _bad_char(self, pos: int, ch: str) -> None:
        if ch == "^":
            raise ParseError(
                "unknown character '^': XOR is not supported in v1",
                pos,
                self.source,
            )
        raise ParseError(f"unknown character '{ch}'", pos, self.source)


def parse(source: str, mode: str = "single") -> Expr:
    """Parse ``source`` as a Boolean expression.

    ``mode`` is ``single`` (each letter is a variable) or ``multi``
    (identifiers are ``[A-Za-z_][A-Za-z0-9_]*``).
    """
    if mode not in ("single", "multi"):
        raise ValueError(f"unknown mode {mode!r}")
    if source is None:
        raise ParseError("empty input", 0, "")
    return _Parser(source, mode).parse()
