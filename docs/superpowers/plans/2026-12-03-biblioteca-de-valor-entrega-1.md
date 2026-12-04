# Biblioteca de valor · Entrega 1 (motor) — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el beneficio de cada medida salga de modelos de valor versionados y aprobables, sin cambiar ningún resultado actual.

**Architecture:** Un intérprete de fórmulas (`epm_formulas.py`) y una biblioteca (`epm_value_library.py`) que produce los mismos `DriverInput` que ya consume `ValueEngine`. La biblioteca queda **apagada** (`value_framework.enabled: false`) hasta que el usuario revise las diferencias de importación y autorice encenderla.

**Tech Stack:** Python 3, librería estándar (`ast`, `json`, `dataclasses`), `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-03-biblioteca-de-valor-y-roles-design.md`

## Global Constraints
- Fórmulas: devuelven beneficio anual en COP; pueden usar `anio` (1..H). Operadores `+ - * / **`, comparaciones, `min`, `max`, `abs`, `si`, `vf_lineal`, `vf_s`. **Nunca `eval`/`exec`/`compile` de código.**
- Valor del reto = peso del reto × Σ(peso del modelo × valor del modelo).
- Fijo en el motor: forma del VNT, descuento, rezago, CAPEX, OPEX, aplazamiento.
- Mismas respuestas ⇒ mismo VNT que hoy, por indicador y negocio (36 indicadores).
- Versiones publicadas inmutables; nada se borra. Quien propone no aprueba.
- Sin dependencias nuevas. Sin actualizar Streamlit en esta entrega.
- Rama `vl-entrega-1`; commits locales; **sin push ni fusión sin pedido del usuario**.
- `epm_core.py` está en CRLF: conservar finales de línea.
- Cada prueba nueva se ve fallar antes de implementar.
- Línea base: `python -X utf8 -B test_suite_epm_full.py` → 401 OK; `python -X utf8 -B simulaciones_epm_aip.py` → 103/103.

## Decisión de este plan (revisar)
La unidad que se propone, aprueba y publica es **la versión completa del marco** (modelos, precios, pesos, asignaciones). Un modelo queda identificado por la versión en que cambió.

## Review Focus
1. Importar un archivo cuya columna está en una unidad distinta a la del modelo (OPEX en COP/año frente a MM COP/año) no debe cargar un valor un millón de veces mayor: se convierte o se rechaza (Task 8).
2. Una fórmula como `9**9**9` o de miles de términos no debe colgar el proceso: error (Task 1).
3. Biblioteca encendida con archivos faltantes o dañados: error visible, nunca volver en silencio a los precios viejos (Task 8).
4. Dos borradores sobre la misma versión: el segundo no puede publicarse encima sin rehacerse (Task 3).
5. Recalcular un proyecto cuya respuesta apunta a una medida que ya no existe: error con la lista, no descartarla (Task 7).

## Archivos
| Archivo | Responsabilidad |
|---|---|
| `epm_formulas.py` (nuevo) | Analizar, validar y evaluar fórmulas |
| `epm_value_library.py` (nuevo) | Tipos, validación, versiones, aprobación, adaptador, migración, comparación |
| `test_value_library.py` (nuevo) | Pruebas de esta entrega |
| `epm_core.py` | Serie anual, versión en proyecto y resultado, control en optimizadores, gancho de importación, `DEFAULTS` |
| `app_epm_aip_full_enterprise.py` | El asistente arma beneficios por la biblioteca |
| `config.json`, `.gitignore` | Clave `value_framework`; permitir los archivos nuevos y `value_framework/**` |

---

### Task 1: Intérprete de fórmulas
**Files:** Create `epm_formulas.py`, `test_value_library.py`; Modify `.gitignore` (agregar `!epm_formulas.py`, `!epm_value_library.py`, `!test_value_library.py`, `!value_framework/**`).

**Interfaces — Produces:** `class FormulaError(ValueError)`; `compile_formula(text: str, names: set[str]) -> Formula`; `Formula.evaluate(values: dict[str, float]) -> float`; `Formula.names: frozenset[str]`; `Formula.divisors: tuple[ast.expr, ...]`.

- [ ] **Step 1: Pruebas**
```python
import unittest
from epm_formulas import compile_formula, FormulaError

class Formulas(unittest.TestCase):
    def ev(self, text, **v):
        return compile_formula(text, set(v)).evaluate(v)

    def test_operaciones_y_funciones(self):
        self.assertEqual(self.ev("(a - b) * P", a=500, b=50, P=335000), 150750000)
        self.assertEqual(self.ev("si(a > 10, a, 0) + max(a, 3) + min(a, 3) + abs(-a)", a=5), 18)
        self.assertEqual(self.ev("vf_lineal(a, 1000)", a=5), 500)

    def test_rechaza_codigo(self):
        for t in ("__import__('os')", "a.real", "a[0]", "[a]", "lambda: 1", "open('x')", "'x'", "a if a else 0"):
            with self.assertRaises(FormulaError, msg=t):
                compile_formula(t, {"a"})

    def test_variable_no_declarada(self):
        with self.assertRaises(FormulaError):
            compile_formula("a * z", {"a"})

    def test_sin_abusos_ni_no_finitos(self):
        for t in ("9**9**9", "a + " * 400 + "a"):
            with self.assertRaises(FormulaError, msg=t[:20]):
                self.ev(t, a=1)
        with self.assertRaises(FormulaError):
            self.ev("a / b", a=1, b=0)

    def test_si_no_evalua_la_rama_descartada(self):
        self.assertEqual(self.ev("si(b > 0, a / b, 0)", a=1, b=0), 0)
```
- [ ] **Step 2:** `python -X utf8 -B -m unittest test_value_library -v` → FAIL `No module named 'epm_formulas'`.
- [ ] **Step 3:** Implementar con `ast.parse(mode="eval")` y recorrido con lista blanca de nodos; límites 500 caracteres y 200 nodos; todas las constantes a `float` (así `**` desborda en `OverflowError` → `FormulaError`); resultado no finito o complejo → `FormulaError`. `vf_lineal` y `vf_s(puntaje, escala, inflexion, pendiente)` reutilizan `ValueEngine._vf_linear` y `_vf_scurve`.
- [ ] **Step 4:** Mismo comando → PASS.
- [ ] **Step 5:** `git switch -c vl-entrega-1 && git add .gitignore epm_formulas.py test_value_library.py && git commit -m "feat: interprete seguro de formulas de valor"`

### Task 2: Tipos, validación y archivo del marco
**Files:** Create `epm_value_library.py`; Test `test_value_library.py`.

**Interfaces — Produces:**
`Question(var: str, text: str, unit: str, kind: str = "number", required: bool = True, minimum: float | None = 0.0, maximum: float | None = None, options: dict[str, float] | None = None)`;
`Price(code: str, name: str, value: float, unit: str, source: str = "", valid_from: str = "")`;
`ValueModel(id: str, measure: str, name: str, vd_id: str, unit: str, questions: list[Question], formula: str, prices: dict[str, str], source: str = "")` (`prices`: alias en la fórmula → código de precio);
`Assignment(model_id: str, bu: str, weight: float = 1.0)`;
`Framework(version: int, retos: dict[str, str], models: dict[str, ValueModel], prices: dict[str, Price], assignments: list[Assignment], reto_weights: dict[str, dict[str, float]])`;
`framework_to_dict(fw) -> dict`; `framework_from_dict(d) -> Framework`; `validate(fw) -> list[str]`.

- [ ] **Step 1: Pruebas** — ayudante `_fw()` con un modelo `TyD.VD-1-A` (`formula="delta * P"`, precio 335000), y:
```python
    def test_marco_valido_y_ida_y_vuelta(self):
        fw = _fw()
        self.assertEqual(validate(fw), [])
        self.assertEqual(framework_from_dict(framework_to_dict(fw)), fw)

    def test_errores(self):
        casos = {
            "precio": lambda f: f.prices.clear(),
            "no declarada": lambda f: setattr(f.models["TyD.VD-1-A"], "formula", "delta * Q"),
            "divisor": lambda f: setattr(f.models["TyD.VD-1-A"], "formula", "P / delta"),
            "unidad": lambda f: setattr(f.models["TyD.VD-1-A"], "unit", ""),
            "peso": lambda f: setattr(f.assignments[0], "weight", -1.0),
            "VD-1-F": lambda f: setattr(f.models["TyD.VD-1-A"], "measure", "VD-1-F"),
            "duplicada": lambda f: f.assignments.append(Assignment("TyD.VD-1-A", "TyD")),
        }
        for clave, romper in casos.items():
            fw = _fw(); romper(fw)
            self.assertTrue(any(clave in e for e in validate(fw)), (clave, validate(fw)))
```
- [ ] **Step 2:** Ejecutar → FAIL (módulo inexistente).
- [ ] **Step 3:** Implementar. Regla de divisores: se acepta solo constante ≠ 0, alias de precio ≠ 0, variable con `minimum > 0` o `maximum < 0`, o `max(…, constante > 0)`. Además evaluar la fórmula en los extremos declarados (y `anio` 1 y 150) y reportar fallos. «duplicada»: misma medida asignada dos veces al mismo negocio.
- [ ] **Step 4:** PASS. - [ ] **Step 5:** Commit `feat: tipos y validacion del marco de valor`.

### Task 3: Versiones y aprobación
**Files:** Modify `epm_value_library.py`, `test_value_library.py`.

**Interfaces — Produces:** `Actor(user_id: str, can_approve: bool = False)` (todo `Actor` es admin);
`FrameworkStore(root: Path)` con `initialize(fw, actor) -> int`, `versions() -> list[int]`, `load(version: int) -> Framework`, `active() -> Framework`, `set_active(version, actor)`, `create_draft(from_version, actor) -> str`, `load_draft(id) -> Framework`, `save_draft(id, fw, actor)`, `propose(id, actor, reason)`, `approve(id, actor) -> int`, `reject(id, actor, comment)`, `revert(version, actor, reason) -> int`, `status(id) -> str`, `log() -> list[dict]`.
Disco: `versions/v0001.json` (creado en modo `x`), `drafts/<id>.json`, `index.json` (vigente y bitácora con quién, cuándo, acción, motivo, cambios).

- [ ] **Step 1: Pruebas** (directorio temporal; `ana = Actor("ana")`, `luis = Actor("luis", can_approve=True)`)
```python
    def test_ciclo_completo(self):
        d = self.s.create_draft(1, ana); f = self.s.load_draft(d)
        f.prices["VD-1-A"].value = 400000.0; self.s.save_draft(d, f, ana)
        self.s.propose(d, ana, "actualiza XM"); self.assertEqual(self.s.status(d), "propuesto")
        self.assertEqual(self.s.approve(d, luis), 2)
        self.assertEqual(self.s.load(1).prices["VD-1-A"].value, 335000.0)
        self.assertEqual(self.s.active().version, 1)   # publicar no cambia la vigente
        self.s.set_active(2, luis); self.assertEqual(self.s.active().version, 2)
        self.assertIn("actualiza XM", str(self.s.log()))

    def test_permisos(self):
        d = self.s.create_draft(1, luis); self.s.propose(d, luis, "x")
        with self.assertRaises(PermissionError): self.s.approve(d, luis)   # propone
        with self.assertRaises(PermissionError): self.s.approve(d, ana)    # sin permiso
        with self.assertRaises(PermissionError): self.s.revert(1, ana, "x")

    def test_modificar_propuesta_vuelve_a_borrador(self):
        d = self.s.create_draft(1, ana); self.s.propose(d, ana, "x")
        self.s.save_draft(d, self.s.load_draft(d), ana)
        self.assertEqual(self.s.status(d), "borrador")

    def test_no_se_propone_invalido_ni_sin_motivo(self):
        d = self.s.create_draft(1, ana)
        with self.assertRaises(ValueError): self.s.propose(d, ana, " ")
        f = self.s.load_draft(d); f.prices.clear(); self.s.save_draft(d, f, ana)
        with self.assertRaises(ValueError): self.s.propose(d, ana, "x")

    def test_borrador_atrasado_no_pisa(self):
        a, b = self.s.create_draft(1, ana), self.s.create_draft(1, ana)
        for d in (a, b): self.s.propose(d, ana, "x")
        self.s.approve(a, luis)
        with self.assertRaises(ValueError): self.s.approve(b, luis)

    def test_revertir_crea_version_nueva(self):
        d = self.s.create_draft(1, ana); self.s.propose(d, ana, "x"); self.s.approve(d, luis)
        self.assertEqual(self.s.revert(1, luis, "error"), 3)
        self.assertEqual(self.s.versions(), [1, 2, 3])
```
- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Implementar; escritura de `index.json` y borradores por archivo temporal + `os.replace`. «Atrasado» = la base del borrador no es la última versión publicada. `reject` exige comentario y deja «borrador».
- [ ] **Step 4:** PASS. - [ ] **Step 5:** Commit `feat: versiones y aprobacion del marco`.

### Task 4: Beneficio que varía por año
**Files:** Modify `epm_core.py` (`SubCriterionInput` ~L2228, `ValueEngine._calc_subcriterion` ~L3993).
**Interfaces — Produces:** `SubCriterionInput.annual_series_cop: list[float] | None = None`; si existe: valor = `weight × Σ_{t=1..H} serie[t-1]/(1+WACC)^t`.

- [ ] **Step 1: Pruebas**
```python
    def test_serie_constante_igual_a_anualidad(self):
        a = SubCriterionInput(id="x", label="x", type="monetizable", delta_annual=100.0, price_per_unit=1.0)
        b = SubCriterionInput(id="x", label="x", type="monetizable", annual_series_cop=[100.0] * 150)
        for h in (1, 10, 40):
            self.assertAlmostEqual(self.e._calc_subcriterion(a, h), self.e._calc_subcriterion(b, h), places=6)

    def test_serie_rampa_y_serie_corta(self):
        s = SubCriterionInput(id="x", label="x", type="monetizable", annual_series_cop=[0.0, 100.0])
        self.assertAlmostEqual(self.e._calc_subcriterion(s, 2), 100.0 / (1 + self.e.wacc) ** 2)
        with self.assertRaises(ValueError): self.e._calc_subcriterion(s, 3)
```
- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Implementar. - [ ] **Step 4:** PASS y suite completa 401 OK. - [ ] **Step 5:** Commit.

### Task 5: Adaptador de respuestas a beneficios
**Files:** Modify `epm_value_library.py`.
**Interfaces — Produces:**
`legacy_drivers(sub_criteria: dict, answers: dict[str, float], methodology: str) -> list[DriverInput]` (extracción literal del bloque del asistente, `app_epm_aip_full_enterprise.py` ~L7229-7261);
`build_drivers(fw, bu: str, answers: dict[str, dict[str, float]], methodology: str = "driver_based", years: int = 150) -> list[DriverInput]` (clave: código de medida).

- [ ] **Step 1: Pruebas** — pesos (reto 2.0 × modelo 0.5 deja el valor igual al de peso 1 y 1), `delta <= 0` se omite, formula de dos preguntas `(sin - con) * P` con 500/50 da `delta_annual * price == 150750000`, fórmula con `anio` llena `annual_series_cop[0] == f(1)` y `[9] == f(10)`, respuesta obligatoria faltante → `ValueError`, fuera de `minimum/maximum` → `ValueError`, medida sin modelo en ese negocio → `ValueError` que la nombra.
- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Implementar. Si la fórmula es exactamente `delta * <alias>` con única pregunta `delta`: `delta_annual=delta`, `price_per_unit=precio`. En otro caso `delta_annual=valor`, `price_per_unit=1.0`. Con `methodology == "concept_rating"`: reproducir lo actual (tipo `concept_rating`, omite nivel ≤ 3). Peso del reto → `DriverInput.weight`; peso del modelo → `SubCriterionInput.weight`.
- [ ] **Step 4:** PASS. - [ ] **Step 5:** Commit.

### Task 6: Migración y equivalencia
**Files:** Modify `epm_value_library.py`; Create `value_framework/versions/v0001.json`, `value_framework/index.json`.
**Interfaces — Produces:** `migrate_catalog(bu_config: dict, retos: dict[str, str]) -> Framework`.
Reglas: un modelo `"{bu}.{codigo}"` por indicador; pregunta `delta` (unidad del indicador, mínimo 0); fórmula `delta * P`; código de precio = código del indicador si nombre, unidad y valor coinciden en todos sus negocios, si no `codigo@bu`; pesos 1.0; fuente = `_fuente`.

- [ ] **Step 1: Prueba**
```python
    def test_equivalencia_de_los_36(self):
        fw = migrate_catalog(BU_DRIVER_CONFIG, _retos(self.cfg))
        self.assertEqual(len(fw.models), 36); self.assertEqual(validate(fw), [])
        for bu, d in BU_DRIVER_CONFIG.items():
            for code, info in d["sub_criteria"].items():
                for met in ("driver_based", "asset_aware", "concept_rating"):
                    q = 7.0 if met == "concept_rating" else 123.45
                    viejo = legacy_drivers({code: info}, {code: q}, met)
                    nuevo = build_drivers(fw, bu, {code: {"delta": q}}, met)
                    self.assertEqual(self.vnt(bu, viejo), self.vnt(bu, nuevo), (bu, code, met))
```
(`vnt` evalúa `_make_project(bu=…, drivers=…)` y devuelve `net_value_COP`; para `Todos` usa `bu="TyD"` en el proyecto.)
- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Implementar y generar la versión 1 con `FrameworkStore.initialize` (actor `migracion`). - [ ] **Step 4:** PASS. - [ ] **Step 5:** Commit.

### Task 7: Versión usada, recálculo y optimización
**Files:** Modify `epm_core.py` (`ProjectInput`, `ValueEngine.evaluate` ~L4538, `PortfolioOptimizer.optimize`, `EnterpriseOptimizer.optimize`), `epm_value_library.py`.
**Interfaces — Produces:** `ProjectInput.framework_version: int = 0`, `value_answers: dict = {}`, `value_methodology: str = ""`; resultado `evaluate()["framework_version"]`;
`rebuild(project, fw) -> ProjectInput` (copia; no muta); `compare_versions(projects, fw_a, fw_b, engine) -> list[dict]` con `project_id, vnt_a_COP, vnt_b_COP, delta_COP, error`.

- [ ] **Step 1: Pruebas** — `evaluate` devuelve la versión; ambos optimizadores lanzan `ValueError` que nombra los proyectos si hay dos versiones distintas de cero; versión 0 junto a una sola versión no falla; `rebuild` con precio nuevo cambia el VNT y deja intacto el original; `rebuild` con respuesta a medida inexistente → `ValueError` que la nombra; `compare_versions` reporta ese proyecto con `error` y calcula los demás.
- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Implementar `_require_single_framework(projects)` en `epm_core.py` y llamarla al inicio de ambos `optimize`. - [ ] **Step 4:** PASS, suite 401 OK, simulaciones 103/103. - [ ] **Step 5:** Commit.

### Task 8: Interruptor, asistente e importación
**Files:** Modify `epm_core.py` (`DEFAULTS`, `PortfolioLoader._build_drivers` ~L11797), `config.json`, `app_epm_aip_full_enterprise.py` (carga de config ~L1930, bloque ~L7229), `epm_value_library.py`.
**Interfaces — Produces:** config `value_framework: {"enabled": false, "path": "value_framework"}`; `active_framework(config: dict, base_dir: Path) -> Framework | None` (None solo si está apagado); `apply_prices(fw)` actualiza `price_COP` de `BU_DRIVER_CONFIG` en sitio; `import_answers(bu, column_values: dict[str, float], fw) -> tuple[dict, list[str]]`; `compare_import(path, config, fw) -> list[dict]`.
Unidades de columnas: `delta_ens` MWh/año, `delta_saidi` horas-cliente/año, `delta_agua` m3/año, `delta_opex` COP/año, `delta_conex` conexiones. Única conversión admitida: COP/año → MM COP/año (×1e-6). `m³` y `m3` son la misma unidad. Gas no tiene `VD-1-A`.

- [ ] **Step 1: Pruebas**
```python
    def test_opex_se_convierte_de_cop_a_millones(self):
        r, errores = import_answers("TyD", {"delta_opex": 250_000_000.0}, self.fw)
        self.assertEqual((r, errores), ({"VD-2-A": {"delta": 250.0}}, []))

    def test_unidad_incompatible_se_rechaza(self):
        r, errores = import_answers("Gas", {"delta_ens": 10.0}, self.fw)
        self.assertEqual(r, {}); self.assertIn("delta_ens", errores[0])

    def test_encendido_sin_archivos_falla(self):
        cfg = {"value_framework": {"enabled": True, "path": "no_existe"}}
        with self.assertRaises((FileNotFoundError, ValueError)):
            active_framework(cfg, Path(self.tmp))

    def test_apagado_no_cambia_nada(self):
        self.assertIsNone(active_framework({"value_framework": {"enabled": False}}, Path(".")))
```
Más: `index.json` dañado con la biblioteca encendida lanza `ValueError`; importar el mismo CSV con la biblioteca apagada reproduce los drivers actuales; encendida, el error de unidad aparece en `report["warnings"]`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implementar. El asistente llama `legacy_drivers` si está apagado y `build_drivers` si está encendido, y guarda `value_answers`, `value_methodology`, `framework_version`. Un archivo dañado muestra `st.error` y detiene. Encendida, las casillas de precio de Config quedan deshabilitadas con el texto «Los precios se administran en la biblioteca de valor», para que quede una sola lista.
- [ ] **Step 4:** PASS; suite 401; simulaciones 103/103; AppTest del asistente de punta a punta con el interruptor apagado y encendido (mismo VNT en T&D con un indicador).
- [ ] **Step 5:** Commit.

### Task 9: Informe de diferencias, registro y cierre
**Files:** Modify `REGISTRO_ASUNTOS_ABIERTOS.md`, `AIP_CONTEXTO.md`.
- [ ] **Step 1:** Generar `compare_import` con un archivo de importación de ejemplo de cada negocio y la lista de los 12 códigos con precio distinto; guardar en `docs/superpowers/specs/2026-12-diferencias-de-importacion.md`.
- [ ] **Step 2:** Entrada `### D-30` (causa → cambio → pruebas → lo que sigue abierto, incluido lo de abajo).
- [ ] **Step 3:** Suite completa, `python -X utf8 -B -m unittest test_value_library`, simulaciones; anotar cifras reales.
- [ ] **Step 4:** Commit. Entregar el informe al usuario y **pedir permiso** para encender la biblioteca.

## Fuera de esta entrega (queda registrado)
- **Defecto existente:** con metodología «concept_rating» el asistente entrega beneficio 0 (no hay `scale_max_COP`); comprobado en el motor. Se reproduce para no cambiar resultados; corregirlo necesita las escalas en pesos por indicador.
- Modelos de riesgo (entrega 2), pantallas y usuarios (entrega 3), limpieza de interfaz (entrega 4).
- El asistente de consola (`_capture_sc`) sigue con `value_drivers`.
- `shadow_prices_indicators` no se carga.
