"""Biblioteca de valor: modelos, precios, pesos y versiones del marco.

Produce los mismos DriverInput que consume ValueEngine; la ecuacion del VNT no
cambia aqui.
"""
from __future__ import annotations

import ast
import copy
import itertools
import json
import math
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from epm_core import (BU_DRIVER_CONFIG, DriverInput, PortfolioLoader, SubCriterionInput,
                      ValueEngine)
from epm_formulas import FormulaError, compile_formula

ANIO = "anio"
ANIOS_MAX = 150
MAX_COMBINACIONES = 1024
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
    reto: str = ""                      # rotulo del reto en este negocio, si difiere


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


def _combinaciones(questions: list):
    """Valores extremos a probar, sin exceder MAX_COMBINACIONES."""
    listas = [_extremos(q) for q in questions]
    if math.prod(len(x) for x in listas) > MAX_COMBINACIONES:
        listas = [sorted({min(x), max(x)}) for x in listas]
    if math.prod(len(x) for x in listas) > MAX_COMBINACIONES:
        return [[x[0] for x in listas], [x[-1] for x in listas]]
    return itertools.product(*listas)


def _no_negativo(nodo, model: ValueModel, prices: dict) -> bool:
    """Verdadero solo si los limites declarados garantizan que el nodo es >= 0."""
    if isinstance(nodo, ast.Constant):
        return nodo.value >= 0
    if isinstance(nodo, ast.Name):
        if nodo.id in model.prices:
            p = prices.get(model.prices[nodo.id])
            return p is not None and p.value >= 0
        for q in model.questions:
            if q.var == nodo.id:
                if q.kind == "list":
                    return min(q.options.values()) >= 0
                return q.minimum is not None and q.minimum >= 0
        return nodo.id == ANIO
    if isinstance(nodo, ast.BinOp) and isinstance(nodo.op, (ast.Add, ast.Mult, ast.Div)):
        return all(_no_negativo(x, model, prices) for x in (nodo.left, nodo.right))
    if isinstance(nodo, ast.Call):
        nombre = getattr(nodo.func, "id", "")
        pruebas = [_no_negativo(a, model, prices) for a in nodo.args]
        return (nombre == "max" and any(pruebas)) or (nombre == "min" and all(pruebas))
    return False


def _base_distinta_de_cero(nodo, model: ValueModel, prices: dict) -> bool:
    if _divisor_seguro(nodo, model, prices):
        return True
    if isinstance(nodo, ast.BinOp) and isinstance(nodo.op, ast.Add):
        lados = (nodo.left, nodo.right)
        return (all(_no_negativo(x, model, prices) for x in lados)
                and any(_divisor_seguro(x, model, prices) for x in lados))
    return False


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
    for n in ast.walk(f.arbol):
        if (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow)
                and not _no_negativo(n.right, m, prices)
                and not _base_distinta_de_cero(n.left, m, prices)):
            return [f"{m.id}: una potencia con exponente que puede ser negativo equivale a un "
                    "divisor que puede ser cero."]
    for combo in _combinaciones(m.questions):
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


# ── Respuestas del analista -> beneficios ────────────────────────────────────

def _omitir(valor: float, methodology: str) -> bool:
    """Regla del asistente: calificacion <= 3 o cantidad <= 0 no genera beneficio."""
    return valor <= (3 if methodology == "concept_rating" else 0)


def _armar(items: list) -> list:
    """items: (vd_id, nombre del reto, peso del reto, SubCriterionInput)."""
    grupos: dict = {}
    for vd_id, reto, peso, sc in items:
        grupos.setdefault(vd_id, {"reto": reto, "peso": peso, "scs": []})["scs"].append(sc)
    return [DriverInput(id=vd, reto=g["reto"], sub_criteria=g["scs"], weight=g["peso"])
            for vd, g in grupos.items()]


def legacy_drivers(sub_criteria: dict, answers: dict, methodology: str) -> list:
    """Beneficios como los arma el asistente sin la biblioteca."""
    tipo = "concept_rating" if methodology == "concept_rating" else "monetizable"
    items = []
    for code, info in sub_criteria.items():
        delta = float(answers.get(code, 0.0))
        if _omitir(delta, methodology):
            continue
        items.append((info.get("vd_id", "VD-1"), info.get("reto", ""), 1.0, SubCriterionInput(
            id=code, label=info.get("label", code), type=tipo, delta_annual=delta,
            unit=info.get("unit", ""), price_per_unit=float(info.get("price_COP", 0) or 0),
            weight=1.0)))
    return _armar(items)


def _alias_lineal(m: ValueModel) -> Optional[str]:
    """Alias del precio si el modelo es exactamente `delta * precio`."""
    if len(m.questions) == 1 and m.questions[0].var == "delta" and len(m.prices) == 1:
        alias = next(iter(m.prices))
        if m.formula.replace(" ", "") == f"delta*{alias}":
            return alias
    return None


def _respuestas(m: ValueModel, dadas: dict) -> dict:
    preguntas = {q.var: q for q in m.questions}
    sobran = set(dadas) - set(preguntas)
    if sobran:
        raise ValueError(f"{m.id}: respuestas desconocidas: {', '.join(sorted(sobran))}.")
    out = {}
    for var, q in preguntas.items():
        if var not in dadas:
            if q.required:
                raise ValueError(f"{m.id}: falta la respuesta '{var}'.")
            continue
        v = float(dadas[var])
        if (not math.isfinite(v) or (q.minimum is not None and v < q.minimum)
                or (q.maximum is not None and v > q.maximum)):
            raise ValueError(f"{m.id}: la respuesta '{var}' = {v} esta fuera de los limites.")
        out[var] = v
    return out


def build_drivers(fw: Framework, bu: str, answers: dict, methodology: str = "driver_based",
                  years: int = ANIOS_MAX) -> list:
    """DriverInput desde las respuestas {codigo de medida: {variable: valor}}."""
    asignados = [(a, fw.models[a.model_id]) for a in fw.assignments if a.bu == bu]
    sin_modelo = set(answers) - {m.measure for _, m in asignados}
    if sin_modelo:
        raise ValueError(f"Medidas sin modelo en {bu} (version {fw.version}): "
                         f"{', '.join(sorted(sin_modelo))}.")
    items = []
    for a, m in asignados:
        dadas = answers.get(m.measure)
        if not dadas:
            continue
        valores = _respuestas(m, dadas)
        precios = {alias: fw.prices[code].value for alias, code in m.prices.items()}
        comun = dict(id=m.measure, label=m.name, unit=m.unit, weight=a.weight)
        alias = _alias_lineal(m)
        if alias:
            if _omitir(valores["delta"], methodology):
                continue
            tipo = "concept_rating" if methodology == "concept_rating" else "monetizable"
            sc = SubCriterionInput(type=tipo, delta_annual=valores["delta"],
                                   price_per_unit=float(precios[alias]), **comun)
        else:
            if methodology == "concept_rating":
                raise ValueError(f"{m.id}: la calificacion en escala solo aplica a modelos lineales.")
            f = compile_formula(m.formula, set(valores) | set(precios) | {ANIO})
            if ANIO in f.names:
                serie = [f.evaluate({**valores, **precios, ANIO: t}) for t in range(1, years + 1)]
                sc = SubCriterionInput(type="monetizable", price_per_unit=1.0,
                                       annual_series_cop=serie, **comun)
            else:
                sc = SubCriterionInput(type="monetizable", price_per_unit=1.0,
                                       delta_annual=f.evaluate({**valores, **precios}), **comun)
        items.append((m.vd_id, m.reto or fw.retos[m.vd_id],
                      fw.reto_weights.get(bu, {}).get(m.vd_id, 1.0), sc))
    return _armar(items)


# ── Recalculo y comparacion ──────────────────────────────────────────────────

def rebuild(project, fw: Framework):
    """Copia del proyecto con los beneficios recalculados con otra version."""
    respuestas = copy.deepcopy(project.value_answers)
    if not respuestas and project.drivers:
        raise ValueError(f"Proyecto '{project.id}': no guarda las respuestas; no se puede "
                         "recalcular sin perder sus beneficios.")
    metodo = project.value_methodology or "driver_based"
    asignados = {fw.models[a.model_id].measure: fw.models[a.model_id]
                 for a in fw.assignments if a.bu == project.business_unit}
    for code, monto in project.value_fixed_cop.items():
        m = asignados.get(code)
        alias = _alias_lineal(m) if m else None
        precio = fw.prices[m.prices[alias]].value if alias else 0.0
        if not precio:
            raise ValueError(f"Proyecto '{project.id}': la medida {code} tiene un monto fijo y "
                             f"la version {fw.version} no tiene un modelo lineal con precio.")
        respuestas[code] = {"delta": monto / precio}
    nuevo = copy.deepcopy(project)
    nuevo.drivers = (build_drivers(fw, project.business_unit, respuestas, metodo)
                     if respuestas else [])
    nuevo.value_answers = respuestas
    nuevo.framework_version = fw.version
    return nuevo


def compare_versions(projects: list, fw_a: Framework, fw_b: Framework, engine) -> list:
    """VNT de cada proyecto con dos versiones. Un proyecto que no se puede recalcular se
    reporta con su error."""
    filas = []
    for p in projects:
        fila = {"project_id": p.id, "vnt_a_COP": None, "vnt_b_COP": None,
                "delta_COP": None, "error": ""}
        try:
            fila["vnt_a_COP"] = engine.evaluate(rebuild(p, fw_a))["net_value_COP"]
            fila["vnt_b_COP"] = engine.evaluate(rebuild(p, fw_b))["net_value_COP"]
            fila["delta_COP"] = fila["vnt_b_COP"] - fila["vnt_a_COP"]
        except ValueError as e:
            fila["error"] = str(e)
        filas.append(fila)
    return filas


# ── Interruptor, precios del asistente e importacion ─────────────────────────

def active_framework(config: dict, base_dir: Path) -> Optional[Framework]:
    """Version vigente si la biblioteca esta encendida; None si esta apagada. Encendida y
    sin archivos validos es un error: nunca se cae en silencio a la lista anterior."""
    seccion = config.get("value_framework") or {}
    encendida = seccion.get("enabled", False)
    if not isinstance(encendida, bool):
        raise ValueError("value_framework.enabled debe ser true o false.")
    if not encendida:
        return None
    return FrameworkStore(Path(base_dir) / seccion.get("path", "value_framework")).active()


def apply_prices(fw: Framework, catalog: Optional[dict] = None) -> None:
    """Lleva al catalogo del asistente el precio de cada modelo lineal del marco."""
    catalog = BU_DRIVER_CONFIG if catalog is None else catalog
    # El catalogo comparte sus diccionarios con el config cargado: se copian antes de escribir,
    # o guardar la configuracion dejaria los precios del marco en config.json.
    for bu in {a.bu for a in fw.assignments} & set(catalog):
        catalog[bu] = copy.deepcopy(catalog[bu])
    for a in fw.assignments:
        m = fw.models[a.model_id]
        info = catalog.get(a.bu, {}).get("sub_criteria", {}).get(m.measure)
        alias = _alias_lineal(m)
        if info is not None and alias:
            info["price_COP"] = fw.prices[m.prices[alias]].value


# columna del archivo -> (medida o medida por negocio, unidad en que llega el dato)
COLUMNAS_IMPORTACION = {
    "delta_ens": ("VD-1-A", "MWh/año"),
    "delta_saidi": ("VD-1-B", "horas-cliente/año"),
    "delta_agua": ("VD-1-C", "m3/año"),
    "delta_opex": ("VD-2-A", "COP/año"),
    "delta_conex": ({"TyD": "VD-3-A", "AyA": "VD-3-B", "Gas": "VD-3-C"}, "conexiones"),
}
CONVERSIONES = {("COP/año", "MM COP/año"): 1e-6}


def import_answers(bu: str, column_values: dict, fw: Framework) -> tuple:
    """Columnas delta_* -> (respuestas, errores). Una unidad que no coincide no se adivina."""
    modelos = {fw.models[a.model_id].measure: fw.models[a.model_id]
               for a in fw.assignments if a.bu == bu}
    respuestas, errores = {}, []
    for col, valor in column_values.items():
        if col not in COLUMNAS_IMPORTACION or not valor or valor <= 0:
            continue
        medida, unidad = COLUMNAS_IMPORTACION[col]
        if isinstance(medida, dict):
            medida = medida.get(bu)
        m = modelos.get(medida)
        if m is None:
            errores.append(f"{col}: el negocio {bu} no tiene la medida "
                           f"{medida or 'asociada'}; el valor no se importa.")
            continue
        if not _alias_lineal(m):
            errores.append(f"{col}: el modelo {m.id} requiere otras respuestas; "
                           "el valor no se importa.")
            continue
        destino = m.unit.replace("³", "3")
        factor = 1.0 if destino == unidad else CONVERSIONES.get((unidad, destino))
        if factor is None:
            errores.append(f"{col}: llega en {unidad} y la medida {medida} de {bu} usa "
                           f"{m.unit}; el valor no se importa.")
            continue
        respuestas[medida] = {"delta": valor * factor}
    return respuestas, errores


def compare_import(path, config: dict, fw: Framework) -> list:
    """VNT por proyecto al importar un archivo con la biblioteca apagada y con `fw`."""
    apagada = copy.deepcopy(config)
    apagada["value_framework"] = {"enabled": False}
    actual, con_marco = PortfolioLoader(apagada), PortfolioLoader(apagada)
    con_marco.framework = fw
    antes, _ = actual.from_path(str(path))
    despues, reporte = con_marco.from_path(str(path))
    motor = ValueEngine(apagada)
    filas = []
    for a, b in zip(antes, despues):
        va = motor.evaluate(a)["net_value_COP"]
        vb = motor.evaluate(b)["net_value_COP"]
        filas.append({"project_id": a.id, "business_unit": a.business_unit,
                      "vnt_actual_COP": va, "vnt_biblioteca_COP": vb, "delta_COP": vb - va,
                      "avisos": [w for w in reporte["warnings"] if w.startswith(f"{b.id}:")]})
    return filas


# ── Migracion del catalogo del asistente ─────────────────────────────────────

def catalog_retos(bu_config: dict) -> dict:
    """vd_id -> nombre general del reto (el mas corto que usa el catalogo)."""
    nombres: dict = {}
    for d in bu_config.values():
        for info in d["sub_criteria"].values():
            nombres.setdefault(info["vd_id"], set()).add(info.get("reto", ""))
    return {vd: min(n, key=lambda x: (len(x), x)) for vd, n in sorted(nombres.items())}


def migrate_catalog(bu_config: dict, retos: dict) -> Framework:
    """Version 1: un modelo lineal `delta * P` por indicador y negocio."""
    variantes: dict = {}
    for d in bu_config.values():
        for code, info in d["sub_criteria"].items():
            variantes.setdefault(code, set()).add(
                (info.get("label", code), info.get("unit", ""), float(info["price_COP"])))
    modelos, precios, asignaciones = {}, {}, []
    for bu, d in bu_config.items():
        for code, info in d["sub_criteria"].items():
            nombre, unidad = info.get("label", code), info.get("unit", "")
            pcode = code if len(variantes[code]) == 1 else f"{code}@{bu}"
            fuente = info.get("_fuente", "")
            precios[pcode] = Price(pcode, nombre, float(info["price_COP"]),
                                   f"COP por {unidad}", fuente)
            mid = f"{bu}.{code}"
            reto = info.get("reto", "")
            modelos[mid] = ValueModel(
                id=mid, measure=code, name=nombre, vd_id=info["vd_id"], unit=unidad,
                questions=[Question("delta", nombre, unidad)], formula="delta * P",
                prices={"P": pcode}, source=fuente,
                reto="" if reto == retos.get(info["vd_id"]) else reto)
            asignaciones.append(Assignment(mid, bu))
    return Framework(version=1, retos=dict(retos), models=modelos, prices=precios,
                     assignments=asignaciones, reto_weights={})


# ── Versiones y aprobacion ───────────────────────────────────────────────────

@dataclass(frozen=True)
class Actor:
    """Usuario admin. `can_approve` habilita aprobar, publicar y revertir."""
    user_id: str
    can_approve: bool = False


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _leer(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8"))


def _escribir(ruta: Path, datos: dict) -> None:
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ruta)


def _cambios(antes: Framework, despues: Framework) -> list:
    out = []
    for code in sorted(set(antes.prices) | set(despues.prices)):
        a, b = antes.prices.get(code), despues.prices.get(code)
        if a != b:
            out.append(f"precio {code}: {a.value if a else '-'} -> {b.value if b else '-'}")
    for mid in sorted(set(antes.models) | set(despues.models)):
        a, b = antes.models.get(mid), despues.models.get(mid)
        if a != b:
            out.append(f"modelo {mid}: {a.formula if a else '-'} -> {b.formula if b else '-'}")
    pa = {(x.model_id, x.bu): x.weight for x in antes.assignments}
    pb = {(x.model_id, x.bu): x.weight for x in despues.assignments}
    for k in sorted(set(pa) | set(pb)):
        if pa.get(k) != pb.get(k):
            out.append(f"asignacion {k[0]} en {k[1]}: {pa.get(k, '-')} -> {pb.get(k, '-')}")
    for bu in sorted(set(antes.reto_weights) | set(despues.reto_weights)):
        a, b = antes.reto_weights.get(bu, {}), despues.reto_weights.get(bu, {})
        if a != b:
            out.append(f"pesos de reto {bu}: {a} -> {b}")
    return out


def _exigir_motivo(texto: str) -> str:
    if not (texto or "").strip():
        raise ValueError("Se requiere un motivo o comentario.")
    return texto.strip()


def _exigir_aprobador(actor: Actor) -> None:
    if not actor.can_approve:
        raise PermissionError(f"{actor.user_id} no tiene permiso de aprobar.")


class FrameworkStore:
    """Versiones publicadas (inmutables), borradores y bitacora en disco."""

    def __init__(self, root: Path):
        self.root = Path(root)

    # lectura
    def _ruta_version(self, v: int) -> Path:
        return self.root / "versions" / f"v{int(v):04d}.json"

    def _ruta_borrador(self, draft_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{12}", draft_id or ""):
            raise ValueError(f"Identificador de borrador invalido: {draft_id!r}")
        return self.root / "drafts" / f"{draft_id}.json"

    def _indice(self) -> dict:
        d = _leer(self.root / "index.json")
        if not isinstance(d, dict) or "active" not in d or "log" not in d:
            raise ValueError(f"Indice del marco de valor invalido en {self.root}")
        return d

    def versions(self) -> list:
        return sorted(int(p.stem[1:]) for p in (self.root / "versions").glob("v*.json"))

    def load(self, version: int) -> Framework:
        fw = framework_from_dict(_leer(self._ruta_version(version)))
        errores = validate(fw)
        if errores:
            raise ValueError(f"La version {version} no es valida: {errores[:3]}")
        return fw

    def active(self) -> Framework:
        return self.load(self._indice()["active"])

    def log(self) -> list:
        return self._indice()["log"]

    def load_draft(self, draft_id: str) -> Framework:
        return framework_from_dict(_leer(self._ruta_borrador(draft_id))["framework"])

    def status(self, draft_id: str) -> str:
        return _leer(self._ruta_borrador(draft_id))["status"]

    # escritura
    def _anotar(self, indice: dict, actor: Actor, accion: str, **extra) -> None:
        indice["log"].append({"quien": actor.user_id, "cuando": _ahora(), "accion": accion, **extra})
        _escribir(self.root / "index.json", indice)

    def _publicar(self, fw: Framework) -> None:
        errores = validate(fw)
        if errores:
            raise ValueError(f"No se puede publicar: {errores}")
        with open(self._ruta_version(fw.version), "x", encoding="utf-8") as f:
            json.dump(framework_to_dict(fw), f, ensure_ascii=False, indent=1)

    def initialize(self, fw: Framework, actor: Actor) -> int:
        (self.root / "versions").mkdir(parents=True, exist_ok=True)
        (self.root / "drafts").mkdir(parents=True, exist_ok=True)
        if self.versions():
            raise ValueError(f"El marco ya esta inicializado en {self.root}")
        fw.version = 1
        self._publicar(fw)
        self._anotar({"active": 1, "log": []}, actor, "inicializar", version=1)
        return 1

    def set_active(self, version: int, actor: Actor) -> None:
        _exigir_aprobador(actor)
        self.load(version)
        indice = self._indice()
        indice["active"] = int(version)
        self._anotar(indice, actor, "marcar vigente", version=int(version))

    def create_draft(self, from_version: int, actor: Actor) -> str:
        fw = self.load(from_version)
        draft_id = uuid.uuid4().hex[:12]
        (self.root / "drafts").mkdir(parents=True, exist_ok=True)
        _escribir(self._ruta_borrador(draft_id), {
            "base": from_version, "status": "borrador", "autor": actor.user_id,
            "framework": framework_to_dict(fw)})
        self._anotar(self._indice(), actor, "crear borrador", borrador=draft_id, base=from_version)
        return draft_id

    def _borrador(self, draft_id: str, estados: tuple) -> dict:
        d = _leer(self._ruta_borrador(draft_id))
        if d["status"] not in estados:
            raise ValueError(f"El borrador {draft_id} esta '{d['status']}'.")
        return d

    def save_draft(self, draft_id: str, fw: Framework, actor: Actor) -> None:
        d = self._borrador(draft_id, ("borrador", "propuesto"))
        d["framework"] = framework_to_dict(fw)
        d["status"] = "borrador"
        d.pop("propuso", None)
        _escribir(self._ruta_borrador(draft_id), d)
        self._anotar(self._indice(), actor, "guardar borrador", borrador=draft_id)

    def propose(self, draft_id: str, actor: Actor, reason: str) -> None:
        reason = _exigir_motivo(reason)
        d = self._borrador(draft_id, ("borrador",))
        errores = validate(framework_from_dict(d["framework"]))
        if errores:
            raise ValueError(f"El borrador tiene errores: {errores}")
        d.update(status="propuesto", propuso=actor.user_id, motivo=reason)
        _escribir(self._ruta_borrador(draft_id), d)
        self._anotar(self._indice(), actor, "proponer", borrador=draft_id, motivo=reason)

    def approve(self, draft_id: str, actor: Actor) -> int:
        _exigir_aprobador(actor)
        d = self._borrador(draft_id, ("propuesto",))
        if d["propuso"] == actor.user_id:
            raise PermissionError("Quien propone no puede aprobar.")
        ultima = max(self.versions())
        if d["base"] != ultima:
            raise ValueError(f"El borrador parte de la version {d['base']} y ya existe la {ultima}: "
                             "debe rehacerse sobre la ultima.")
        fw = framework_from_dict(d["framework"])
        fw.version = ultima + 1
        cambios = _cambios(self.load(ultima), fw)
        self._publicar(fw)
        d["status"] = "publicado"
        _escribir(self._ruta_borrador(draft_id), d)
        self._anotar(self._indice(), actor, "aprobar", borrador=draft_id, version=fw.version,
                     propuso=d["propuso"], motivo=d["motivo"], cambios=cambios)
        return fw.version

    def reject(self, draft_id: str, actor: Actor, comment: str) -> None:
        _exigir_aprobador(actor)
        comment = _exigir_motivo(comment)
        d = self._borrador(draft_id, ("propuesto",))
        d["status"] = "borrador"
        d.pop("propuso", None)
        _escribir(self._ruta_borrador(draft_id), d)
        self._anotar(self._indice(), actor, "devolver", borrador=draft_id, motivo=comment)

    def revert(self, version: int, actor: Actor, reason: str) -> int:
        _exigir_aprobador(actor)
        reason = _exigir_motivo(reason)
        ultima = max(self.versions())
        fw = self.load(version)
        fw.version = ultima + 1
        cambios = _cambios(self.load(ultima), fw)
        self._publicar(fw)
        self._anotar(self._indice(), actor, "revertir", version=fw.version, a=int(version),
                     motivo=reason, cambios=cambios)
        return fw.version
