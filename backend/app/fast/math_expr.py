"""Arithmetic for the command palette (SPEC-P6.3): an `ast` allow-list, never `eval`, bounded so it can't hang."""
from __future__ import annotations

import ast
import math
import operator
import re
from collections.abc import Callable
from dataclasses import dataclass

MAX_CHARS = 200
MAX_EXPONENT = 1000
MAX_MAGNITUDE = 1e100

_BINARY: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY: dict[type[ast.unaryop], Callable[[float], float]] = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCTIONS: dict[str, Callable[..., float]] = {
    "sqrt": math.sqrt, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil, "log": math.log,
    "ln": math.log, "log10": math.log10, "sin": math.sin, "cos": math.cos, "tan": math.tan, "min": min, "max": max,
}
_CONSTANTS = {"pi": math.pi, "e": math.e}
_WORD = re.compile(r"[a-z_]+")
_PERCENT_OF = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*of\s*", re.IGNORECASE)
_ADD_PERCENT = re.compile(r"([+-])\s*(\d+(?:\.\d+)?)\s*%(?!\s*of)")
_GROUPED = re.compile(r"(?<=\d),(?=\d{3}\b)")


class _Reject(Exception):
    """Not an expression this evaluator accepts."""


@dataclass(frozen=True, slots=True)
class MathAnswer:
    expression: str
    value: float
    display: str


def evaluate(text: str) -> MathAnswer | None:
    """The value of `text` if it is plain arithmetic, else None (so other commands can try it)."""
    source = _normalize(text)
    if not source or len(source) > MAX_CHARS:
        return None
    if any(word not in _FUNCTIONS and word not in _CONSTANTS for word in _WORD.findall(source.lower())):
        return None
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError:
        return None
    if not _has_operation(tree.body):
        return None  # "2024" or "pi" alone: not a calculation
    try:
        value = _eval(tree.body)
    except (_Reject, ArithmeticError, ValueError, TypeError):
        return None
    if isinstance(value, complex) or not math.isfinite(value) or abs(value) > MAX_MAGNITUDE:
        return None
    return MathAnswer(source, float(value), format_number(value))


def format_number(value: float) -> str:
    if float(value).is_integer() and abs(value) < 1e15:
        return f"{int(value):,}"
    return f"{value:,.10g}" if abs(value) < 1e15 else f"{value:.10g}"


def _normalize(text: str) -> str:
    s = text.strip().rstrip("=").strip()
    s = s.replace("×", "*").replace("÷", "/").replace("^", "**").replace("−", "-")
    s = _GROUPED.sub("", s)
    s = _PERCENT_OF.sub(lambda m: f"{m.group(1)}/100*", s)
    s = _ADD_PERCENT.sub(lambda m: f"*(1{m.group(1)}{m.group(2)}/100)", s)
    return s


def _has_operation(node: ast.AST) -> bool:
    return isinstance(node, ast.BinOp | ast.Call) or (isinstance(node, ast.UnaryOp) and _has_operation(node.operand))


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.Name) and node.id.lower() in _CONSTANTS:
        return _CONSTANTS[node.id.lower()]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > MAX_EXPONENT or abs(left) > MAX_MAGNITUDE):
            raise _Reject("exponent too large")
        result = _BINARY[type(node.op)](left, right)
        if isinstance(result, int | float) and abs(result) > MAX_MAGNITUDE:
            raise _Reject("too large")
        return result
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id.lower() in _FUNCTIONS
            and not node.keywords and 1 <= len(node.args) <= 4):
        return _FUNCTIONS[node.func.id.lower()](*(_eval(arg) for arg in node.args))
    raise _Reject(type(node).__name__)
