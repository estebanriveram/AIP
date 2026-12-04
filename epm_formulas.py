"""Formulas de los modelos de valor.

Se analizan con `ast` y se recorren con una lista blanca de nodos: nunca se
ejecuta codigo del usuario.
"""
from __future__ import annotations

import ast
import math
import operator
from dataclasses import dataclass

from epm_core import ValueEngine

MAX_CARACTERES = 500
MAX_NODOS = 200

_BINARIAS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
             ast.Div: operator.truediv, ast.Pow: operator.pow}
_UNARIAS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_COMPARAR = {ast.Gt: operator.gt, ast.Lt: operator.lt, ast.GtE: operator.ge,
             ast.LtE: operator.le, ast.Eq: operator.eq, ast.NotEq: operator.ne}

# nombre -> (funcion, cantidad de argumentos; None = dos o mas)
_FUNCIONES = {
    "min": (min, None),
    "max": (max, None),
    "abs": (abs, 1),
    "si": (None, 3),
    "vf_lineal": (lambda p, escala: ValueEngine._vf_linear(None, p, escala), 2),
    "vf_s": (lambda p, escala, inflexion, pendiente:
             ValueEngine._vf_scurve(None, p, escala, inflexion, pendiente), 4),
}


class FormulaError(ValueError):
    """La formula no es valida o no produce un numero finito."""


def _validar(nodo: ast.AST, nombres: set) -> None:
    if isinstance(nodo, ast.Constant):
        if type(nodo.value) not in (int, float):
            raise FormulaError("Solo se admiten constantes numericas.")
        return
    if isinstance(nodo, ast.Name):
        if nodo.id not in nombres:
            raise FormulaError(f"Variable no declarada: '{nodo.id}'.")
        return
    if isinstance(nodo, ast.BinOp) and type(nodo.op) in _BINARIAS:
        hijos = [nodo.left, nodo.right]
    elif isinstance(nodo, ast.UnaryOp) and type(nodo.op) in _UNARIAS:
        hijos = [nodo.operand]
    elif isinstance(nodo, ast.Compare) and all(type(o) in _COMPARAR for o in nodo.ops):
        hijos = [nodo.left, *nodo.comparators]
    elif (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name)
          and nodo.func.id in _FUNCIONES and not nodo.keywords):
        n = _FUNCIONES[nodo.func.id][1]
        if (n is None and len(nodo.args) < 2) or (n is not None and len(nodo.args) != n):
            raise FormulaError(f"Cantidad de argumentos invalida en '{nodo.func.id}'.")
        hijos = nodo.args
    else:
        raise FormulaError(f"Elemento no permitido: {type(nodo).__name__}.")
    for h in hijos:
        _validar(h, nombres)


def _evaluar(nodo: ast.AST, valores: dict):
    if isinstance(nodo, ast.Constant):
        return float(nodo.value)
    if isinstance(nodo, ast.Name):
        return float(valores[nodo.id])
    if isinstance(nodo, ast.BinOp):
        return _BINARIAS[type(nodo.op)](_evaluar(nodo.left, valores), _evaluar(nodo.right, valores))
    if isinstance(nodo, ast.UnaryOp):
        return _UNARIAS[type(nodo.op)](_evaluar(nodo.operand, valores))
    if isinstance(nodo, ast.Compare):
        izq = _evaluar(nodo.left, valores)
        for op, derecho in zip(nodo.ops, nodo.comparators):
            der = _evaluar(derecho, valores)
            if not _COMPARAR[type(op)](izq, der):
                return 0.0
            izq = der
        return 1.0
    nombre = nodo.func.id
    if nombre == "si":
        rama = nodo.args[1] if _evaluar(nodo.args[0], valores) else nodo.args[2]
        return _evaluar(rama, valores)
    return _FUNCIONES[nombre][0](*[_evaluar(a, valores) for a in nodo.args])


@dataclass(frozen=True)
class Formula:
    texto: str
    arbol: ast.AST
    names: frozenset
    divisors: tuple

    def evaluate(self, values: dict) -> float:
        faltan = self.names - set(values)
        if faltan:
            raise FormulaError(f"Faltan valores para: {', '.join(sorted(faltan))}.")
        try:
            r = _evaluar(self.arbol, values)
        except (ArithmeticError, ValueError) as e:
            raise FormulaError(f"No se pudo evaluar '{self.texto}': {e}") from e
        if isinstance(r, complex) or not math.isfinite(r):
            raise FormulaError(f"'{self.texto}' no produce un numero finito.")
        return float(r)


def compile_formula(text: str, names: set) -> Formula:
    if not text or not text.strip():
        raise FormulaError("La formula esta vacia.")
    if len(text) > MAX_CARACTERES:
        raise FormulaError(f"La formula supera {MAX_CARACTERES} caracteres.")
    try:
        arbol = ast.parse(text.strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError) as e:
        raise FormulaError(f"La formula no se puede leer: {e}") from e
    nodos = list(ast.walk(arbol))
    if sum(isinstance(n, ast.expr) for n in nodos) > MAX_NODOS:
        raise FormulaError(f"La formula supera {MAX_NODOS} elementos.")
    _validar(arbol, set(names))
    usadas = frozenset(n.id for n in nodos
                       if isinstance(n, ast.Name) and n.id not in _FUNCIONES)
    divisores = tuple(n.right for n in nodos
                      if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div))
    return Formula(text.strip(), arbol, usadas, divisores)
