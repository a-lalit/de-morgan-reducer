"""Quine-McCluskey minimization with Petrick's method.

Bit 0 is the first name in sorted order (LSB). The result is a minimal
sum of products: fewer terms, then fewer literals, then a lexicographic
signature. Literals inside a product follow increasing bit index, and
products are ordered by their ASCII printing.
"""

from __future__ import annotations

from collections import defaultdict
from typing import NamedTuple

from demorgan_tool.expr import And, Const, Expr, Not, Or, Var, flatten, print_expr, variables
from demorgan_tool.verify import evaluate

_PETRICK_LIMIT = 8000
_HARD_CAP = 12


class MinimizeError(Exception):
    """The expression is too large to minimize."""


class Prime(NamedTuple):
    value: int
    dashes: int
    covers: frozenset[int]
    lits: int


def _popcount(value: int) -> int:
    return bin(value).count("1")


def _expand(value: int, dashes: int, nvars: int) -> list[int]:
    bits = [i for i in range(nvars) if dashes & (1 << i)]
    base = value & ~dashes
    covered: list[int] = []
    for mask in range(1 << len(bits)):
        term = base
        for j, bit in enumerate(bits):
            if mask & (1 << j):
                term |= 1 << bit
        covered.append(term)
    return covered


def _generate_primes(minterms: list[int], nvars: int) -> list[tuple[int, int]]:
    current: set[tuple[int, int]] = {(m, 0) for m in minterms}
    primes: list[tuple[int, int]] = []
    while current:
        groups: dict[int, list[int]] = defaultdict(list)
        for value, dashes in current:
            groups[dashes].append(value)
        used: set[tuple[int, int]] = set()
        nxt: set[tuple[int, int]] = set()
        for dashes, vals in groups.items():
            buckets: dict[int, list[int]] = defaultdict(list)
            for value in vals:
                buckets[_popcount(value)].append(value)
            for count, left in buckets.items():
                right = buckets.get(count + 1)
                if not right:
                    continue
                for v1 in left:
                    for v2 in right:
                        diff = v1 ^ v2
                        if diff & dashes:
                            continue
                        if _popcount(diff) != 1:
                            continue
                        nv = v1 & ~diff & ~dashes
                        nd = dashes | diff
                        nv &= ~nd
                        nxt.add((nv, nd))
                        used.add((v1, dashes))
                        used.add((v2, dashes))
        for cube in current:
            if cube not in used:
                primes.append(cube)
        current = nxt
    return primes


def _product(prime: Prime, var_names: list[str]) -> Expr:
    lits: list[Expr] = []
    for index, name in enumerate(var_names):
        bit = 1 << index
        if prime.dashes & bit:
            continue
        if prime.value & bit:
            lits.append(Var(name))
        else:
            lits.append(Not(Var(name)))
    if not lits:
        return Const(1)
    if len(lits) == 1:
        return lits[0]
    return And(tuple(lits))


def _signature(primes: list[Prime], var_names: list[str]) -> str:
    parts = [print_expr(_product(p, var_names), "ascii") for p in primes]
    parts.sort()
    return " | ".join(parts)


def _cube_sig(prime: Prime, var_names: list[str]) -> str:
    return print_expr(_product(prime, var_names), "ascii")


def _absorb(products: list[frozenset[int]]) -> list[frozenset[int]]:
    uniq: list[frozenset[int]] = []
    seen: set[frozenset[int]] = set()
    for prod in products:
        if prod in seen:
            continue
        seen.add(prod)
        uniq.append(prod)
    uniq.sort(key=lambda prod: (len(prod), tuple(sorted(prod))))
    kept: list[frozenset[int]] = []
    for prod in uniq:
        if any(earlier.issubset(prod) for earlier in kept):
            continue
        kept.append(prod)
    return kept


def _petrick(clauses: list[list[int]]) -> list[frozenset[int]] | None:
    products: list[frozenset[int]] = [frozenset()]
    for clause in clauses:
        if not clause:
            return None
        new: list[frozenset[int]] = []
        seen: set[frozenset[int]] = set()
        for prod in products:
            for lit in clause:
                nxt = prod | frozenset((lit,))
                if nxt not in seen:
                    seen.add(nxt)
                    new.append(nxt)
        if len(new) > _PETRICK_LIMIT:
            return None
        products = _absorb(new)
        if len(products) > _PETRICK_LIMIT:
            return None
    return products


def _greedy(
    primes: list[Prime],
    candidates: list[int],
    uncovered: list[int],
    var_names: list[str],
) -> list[int]:
    remaining = set(uncovered)
    chosen: list[int] = []
    guard = 0
    while remaining:
        guard += 1
        if guard > len(candidates) + 2:
            raise MinimizeError("greedy cover failed to finish")
        options = [
            j
            for j in range(len(candidates))
            if set(primes[candidates[j]].covers) & remaining
        ]
        if not options:
            raise MinimizeError("no prime covers the remaining minterms")

        def key(j: int) -> tuple[int, int, str]:
            prime = primes[candidates[j]]
            covered = len(set(prime.covers) & remaining)
            return (-covered, prime.lits, _cube_sig(prime, var_names))

        best = min(options, key=key)
        chosen.append(best)
        remaining -= set(primes[candidates[best]].covers)
    return chosen


def _select(primes: list[Prime], onset: list[int], var_names: list[str]) -> list[Prime]:
    onset_set = set(onset)
    coverers: dict[int, list[int]] = defaultdict(list)
    for index, prime in enumerate(primes):
        for minterm in prime.covers:
            if minterm in onset_set:
                coverers[minterm].append(index)
    essential: set[int] = set()
    for ids in coverers.values():
        if len(ids) == 1:
            essential.add(ids[0])
    covered: set[int] = set()
    for index in essential:
        covered |= set(primes[index].covers)
    uncovered = [m for m in onset if m not in covered]
    essential_primes = [primes[i] for i in sorted(essential)]
    if not uncovered:
        return essential_primes
    candidates = [
        i
        for i, prime in enumerate(primes)
        if i not in essential and (set(prime.covers) & set(uncovered))
    ]
    clauses: list[list[int]] = []
    for minterm in uncovered:
        clause = [j for j, ci in enumerate(candidates) if minterm in primes[ci].covers]
        clauses.append(clause)
    products = _petrick(clauses)
    if products is None:
        chosen = _greedy(primes, candidates, uncovered, var_names)
        return essential_primes + [primes[candidates[j]] for j in chosen]

    def cost(prod: frozenset[int]) -> tuple[int, int, str]:
        cubes = essential_primes + [primes[candidates[j]] for j in prod]
        return (len(cubes), sum(c.lits for c in cubes), _signature(cubes, var_names))

    best = min(products, key=cost)
    return essential_primes + [primes[candidates[j]] for j in best]


def _cover_to_expr(chosen: list[Prime], var_names: list[str]) -> Expr:
    if not chosen:
        return Const(0)
    products = [_product(p, var_names) for p in chosen]
    products.sort(key=lambda expr: print_expr(expr, "ascii"))
    if len(products) == 1:
        return flatten(products[0])
    return flatten(Or(tuple(products)))


def _check_limits(nvars: int, limit: int) -> None:
    if nvars > _HARD_CAP:
        raise MinimizeError(
            f"Quine-McCluskey hard cap is {_HARD_CAP} variables (got {nvars})"
        )
    if nvars > limit:
        raise MinimizeError(
            f"Quine-McCluskey limit is {limit} variables (got {nvars})"
        )


def _onset(expr: Expr, var_names: list[str]) -> list[int]:
    found: list[int] = []
    nvars = len(var_names)
    for mask in range(1 << nvars):
        env = {var_names[i]: (mask >> i) & 1 for i in range(nvars)}
        if evaluate(expr, env):
            found.append(mask)
    return found


def _primes_for(expr: Expr, limit: int) -> tuple[list[str], list[Prime], list[int]]:
    expr = flatten(expr)
    appearing = variables(expr)
    _check_limits(len(appearing), limit)
    if not appearing:
        value = evaluate(expr, {})
        return [], [], [0] if value else []
    var_names = sorted(appearing)
    onset = _onset(expr, var_names)
    nvars = len(var_names)
    onset_set = set(onset)
    primes: list[Prime] = []
    for value, dashes in _generate_primes(onset, nvars):
        covers = frozenset(_expand(value, dashes, nvars))
        if not covers or not covers <= onset_set:
            continue
        primes.append(Prime(value, dashes, covers, nvars - _popcount(dashes)))
    primes.sort(key=lambda p: (p.lits, p.dashes, p.value))
    return var_names, primes, onset


def list_primes(expr: Expr, limit: int = 12) -> list[dict[str, object]]:
    """Prime implicants as cubes ``{value, dashes, covers, lits}``."""
    _var_names, primes, _onset_terms = _primes_for(expr, limit)
    return [
        {
            "value": prime.value,
            "dashes": prime.dashes,
            "covers": sorted(prime.covers),
            "lits": prime.lits,
        }
        for prime in primes
    ]


def minimize(expr: Expr, limit: int = 10) -> Expr:
    """Minimal sum of products. Raises ``MinimizeError`` above the cap."""
    expr = flatten(expr)
    appearing = variables(expr)
    nvars = len(appearing)
    _check_limits(nvars, limit)
    if nvars == 0:
        return Const(evaluate(expr, {}))
    var_names = sorted(appearing)
    onset = _onset(expr, var_names)
    if not onset:
        return Const(0)
    if len(onset) == 1 << nvars:
        return Const(1)
    _names, primes, onset = _primes_for(expr, limit)
    if not primes:
        raise MinimizeError("Quine-McCluskey found no prime implicants")
    chosen = _select(primes, onset, var_names)
    return _cover_to_expr(chosen, var_names)
