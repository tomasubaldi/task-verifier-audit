"""Tiny AST mutation engine.

Each mutant changes exactly one thing in the source (a comparison, an operator, a
constant, a return value, a condition). If the tests still pass on a mutant, the
tests did not notice that behaviour change.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass

_CMP_SWAP = {
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt,
    ast.Gt: ast.LtE, ast.LtE: ast.Gt, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
    ast.In: ast.NotIn, ast.NotIn: ast.In,
}
_BIN_SWAP = {
    ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv,
    ast.FloorDiv: ast.Mult, ast.Mod: ast.Mult,
}
_BOOL_SWAP = {ast.And: ast.Or, ast.Or: ast.And}
_SYMBOL = {
    ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.GtE: ">=", ast.Gt: ">",
    ast.LtE: "<=", ast.Is: "is", ast.IsNot: "is not", ast.In: "in", ast.NotIn: "not in",
    ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.FloorDiv: "//", ast.Mod: "%",
    ast.And: "and", ast.Or: "or",
}


@dataclass
class Mutant:
    description: str
    line: int
    source: str


def _docstrings(tree):
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                found.add(id(first.value))
    return found


def _sites(tree):
    """Yield (line, description, apply) for every possible mutation, in a stable order."""
    docstrings = _docstrings(tree)
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Compare) and type(node.ops[0]) in _CMP_SWAP:
            old = type(node.ops[0])
            new = _CMP_SWAP[old]
            yield (line, f"comparison {_SYMBOL[old]} -> {_SYMBOL[new]}",
                   lambda n=node, c=new: n.ops.__setitem__(0, c()))
        elif isinstance(node, ast.BinOp) and type(node.op) in _BIN_SWAP:
            old = type(node.op)
            new = _BIN_SWAP[old]
            yield (line, f"operator {_SYMBOL[old]} -> {_SYMBOL[new]}",
                   lambda n=node, c=new: setattr(n, "op", c()))
        elif isinstance(node, ast.BoolOp) and type(node.op) in _BOOL_SWAP:
            old = type(node.op)
            new = _BOOL_SWAP[old]
            yield (line, f"boolean {_SYMBOL[old]} -> {_SYMBOL[new]}",
                   lambda n=node, c=new: setattr(n, "op", c()))
        elif isinstance(node, (ast.If, ast.While)):
            yield (line, "negate condition",
                   lambda n=node: setattr(n, "test", ast.UnaryOp(ast.Not(), n.test)))
        elif isinstance(node, ast.Return) and node.value is not None and not (
                isinstance(node.value, ast.Constant) and node.value.value is None):
            yield (line, "return None",
                   lambda n=node: setattr(n, "value", ast.Constant(None)))
        elif isinstance(node, ast.Constant) and id(node) not in docstrings:
            value = node.value
            if isinstance(value, bool):
                yield (line, f"constant {value} -> {not value}",
                       lambda n=node: setattr(n, "value", not n.value))
            elif isinstance(value, int):
                yield (line, f"constant {value} -> {value + 1}",
                       lambda n=node: setattr(n, "value", n.value + 1))
            elif isinstance(value, str) and value != "":
                yield (line, f"string {value!r} -> 'MUTANT'",
                       lambda n=node: setattr(n, "value", "MUTANT"))


def generate_mutants(source, max_mutants=None):
    """Yield up to ``max_mutants`` single-change mutants of ``source`` (evenly sampled)."""
    total = len(list(_sites(ast.parse(source))))
    indices = list(range(total))
    if max_mutants and total > max_mutants:
        step = total / max_mutants
        indices = sorted({int(i * step) for i in range(max_mutants)})
    original = ast.unparse(ast.parse(source))
    for index in indices:
        tree = ast.parse(source)
        line, description, apply = list(_sites(tree))[index]
        apply()
        ast.fix_missing_locations(tree)
        mutated = ast.unparse(tree)
        if mutated == original:
            continue
        try:
            compile(mutated, "<mutant>", "exec")
        except SyntaxError:
            continue
        yield Mutant(description, line, mutated)
