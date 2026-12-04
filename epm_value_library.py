"""Biblioteca de valor: modelos, precios, pesos y versiones del marco.

Produce los mismos DriverInput que consume ValueEngine; la ecuacion del VNT no
cambia aqui.
"""
from __future__ import annotations

import ast
import itertools
import math
from dataclasses import asdict, dataclass, field
from typing import Optional

from epm_formulas import FormulaError, compile_formula

ANIO = "anio"
ANIOS_MAX = 150
MEDIDAS_RETIRADAS = {"VD-1-F"}          # el motor las bloquea (doble conteo con VD-6)
TIPOS_PREGUNTA = ("number", "scale", "list")


@dataclass
class Question:
    var: str
    text: str
    unit: str
    kind: str = "number"
    required: bool = True
    minimum: Optional[float] = 0.0
    maximum: Optional[float] = None
    options: Optional[dict] = None


@dataclass
class Price:
    code: str
    name: str
    value: float
    unit: str
    source: str = ""
    valid_from: str = ""


@dataclass
class ValueModel:
    id: str
    measure: str
    name: str
    vd_id: str
    unit: str
    questions: list
    formula: str
    prices: dict                        # alias en la formula -> codigo de precio
    source: str = ""


@dataclass
class Assignment:
    model_id: str
    bu: str
    weight: float = 1.0


@dataclass
class Framework:
    version: int
    retos: dict                         # vd_id -> nombre
    models: dict                        # id -> ValueModel
    prices: dict                        # codigo -> Price
    assignments: list
    reto_weights: dict = field(default_factory=dict)   # bu -> {vd_id: peso}


def framework_to_dict(fw: Framework) -> dict:
    return asdict(fw)


def framework_from_dict(d: dict) -> Framework:
    try:
        modelos = {k: ValueModel(**{**m, "questions": [Question(**q) for q in m["questions"]]})
                   for k, m in d["models"].items()}
        return Framework(
            version=int(d["version"]), retos=dict(d["retos"]), models=modelos,
            prices={k: Price(**p) for k, p in d["prices"].items()},
            assignments=[Assignment(**a) for a in d["assignments"]],
            reto_weights={k: dict(v) for k, v in d.get("reto_weights", {}).items()})
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"Marco de valor con estructura invalida: {e!r}") from e


# ── Validacion ───────────────────────────────────────────────────────────────

def _numero(x) -> bool:
    return type(x) in (int, float) and math.isfinite(x)


def _divisor_seguro(nodo, model: ValueModel, prices: dict) -> bool:
    if isinstance(nodo, ast.Constant):
        return nodo.value != 0
    if isinstance(nodo, ast.Name):
        if nodo.id in model.prices:
            p = prices.get(model.prices[nodo.id])
            return p is not None and p.value != 0
        for q in model.questions:
            if q.var == nodo.id:
                return ((q.minimum is not None and q.minimum > 0)
                        or (q.maximum is not None and q.maximum < 0))
        return nodo.id == ANIO
    if isinstance(nodo, ast.Call) and getattr(nodo.func, "id", "") == "max":
        return any(isinstance(a, ast.Constant) and a.value > 0 for a in nodo.args)
    return False


def _extremos(q: Question) -> list:
    if q.kind == "list" and q.options:
        return list(q.options.values())
    return [v for v in (q.minimum, q.maximum) if v is not None] or [1.0]


def _validar_modelo(m: ValueModel, prices: dict) -> list:
    err = []
    if m.measure in MEDIDAS_RETIRADAS:
        err.append(f"{m.id}: la medida {m.measure} esta retirada.")
    if not m.unit.strip():
        err.append(f"{m.id}: falta la unidad de la medida.")
    variables = [q.var for q in m.questions]
    if len(set(variables)) != len(variables) or set(variables) & set(m.prices) or ANIO in variables:
        err.append(f"{m.id}: nombres de variable repetidos o reservados.")
    for q in m.questions:
        if not q.var.isidentifier() or q.kind not in TIPOS_PREGUNTA or not q.unit.strip():
            err.append(f"{m.id}: la pregunta '{q.var}' no tiene variable, tipo o unidad validos.")
        if q.kind == "list" and not q.options:
            err.append(f"{m.id}: la pregunta '{q.var}' no tiene opciones.")
    valores_precio = {}
    for alias, code in m.prices.items():
        p = prices.get(code)
        if p is None:
            err.append(f"{m.id}: falta el precio '{code}'.")
        elif not _numero(p.value) or not p.unit.strip():
            err.append(f"{m.id}: el precio '{code}' no tiene valor o unidad validos.")
        else:
            valores_precio[alias] = p.value
    if err:
        return err
    try:
        f = compile_formula(m.formula, set(variables) | set(m.prices) | {ANIO})
    except FormulaError as e:
        return [f"{m.id}: {e}"]
    for d in f.divisors:
        if not _divisor_seguro(d, m, prices):
            return [f"{m.id}: un divisor puede ser cero con los limites declarados."]
    listas = [_extremos(q) for q in m.questions]
    combos = (itertools.product(*listas) if len(listas) <= 10
              else [[x[0] for x in listas], [x[-1] for x in listas]])
    for combo in combos:
        for anio in (1.0, float(ANIOS_MAX)):
            try:
                f.evaluate({**dict(zip(variables, combo)), **valores_precio, ANIO: anio})
            except FormulaError as e:
                return [f"{m.id}: {e}"]
    return []


def validate(fw: Framework) -> list:
    """Errores que impiden proponer o publicar. Lista vacia = valido."""
    err = []
    for mid, m in fw.models.items():
        if mid != m.id:
            err.append(f"{mid}: el identificador no coincide con el del modelo.")
        if m.vd_id not in fw.retos:
            err.append(f"{m.id}: el reto '{m.vd_id}' no existe.")
        err.extend(_validar_modelo(m, fw.prices))
    vistos = set()
    for a in fw.assignments:
        m = fw.models.get(a.model_id)
        if m is None:
            err.append(f"Asignacion a un modelo inexistente: {a.model_id}.")
            continue
        if not _numero(a.weight) or a.weight < 0:
            err.append(f"{a.model_id} en {a.bu}: peso invalido.")
        if (a.bu, m.measure) in vistos:
            err.append(f"Medida duplicada en {a.bu}: {m.measure}.")
        vistos.add((a.bu, m.measure))
    for bu, pesos in fw.reto_weights.items():
        for vd, w in pesos.items():
            if not _numero(w) or w < 0:
                err.append(f"{bu}/{vd}: peso de reto invalido.")
    return err
