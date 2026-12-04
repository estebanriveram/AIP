"""Pruebas de la biblioteca de valor (entrega 1)."""
import subprocess
import time
import copy, io, json, contextlib, tempfile, unittest
from pathlib import Path

from epm_core import DriverInput, SubCriterionInput, ValueEngine, BU_DRIVER_CONFIG, SensitivityAnalyst, apply_bu_driver_config, PlanVersionStore, PortfolioLoader, DEFAULT_CONFIG, ResourcePeriod, EnterpriseOptimizer, PortfolioOptimizer
from test_suite_epm_full import _cfg, _make_project
from epm_formulas import compile_formula, FormulaError
from epm_value_library import (Actor, Assignment, Framework, FrameworkStore, Price, Question,
                               ValueModel, active_framework, apply_prices, compare_import,
                               import_answers, build_drivers, rebuild, compare_versions, legacy_drivers, migrate_catalog, catalog_retos, framework_from_dict, framework_to_dict, validate)


class Formulas(unittest.TestCase):
    def ev(self, text, **v):
        return compile_formula(text, set(v)).evaluate(v)

    def test_operaciones_y_funciones(self):
        self.assertEqual(self.ev("(a - b) * P", a=500, b=50, P=335000), 150750000)
        self.assertEqual(self.ev("si(a > 10, a, 0) + max(a, 3) + min(a, 3) + abs(-a)", a=5), 13)
        self.assertEqual(self.ev("vf_lineal(a, 1000)", a=5), 500)

    def test_rechaza_codigo(self):
        for t in ("__import__('os')", "a.real", "a[0]", "[a]", "lambda: 1", "open('x')",
                  "'x'", "a if a else 0", "min(a, key=a)", "True"):
            with self.assertRaises(FormulaError, msg=t):
                compile_formula(t, {"a"})

    def test_variable_no_declarada(self):
        with self.assertRaises(FormulaError):
            compile_formula("a * z", {"a"})

    def test_sin_abusos_ni_no_finitos(self):
        for t in ("9**9**9", "a + " * 400 + "a", "(0 - a) ** 0.5"):
            with self.assertRaises(FormulaError, msg=t[:20]):
                self.ev(t, a=1)
        with self.assertRaises(FormulaError):
            self.ev("a / b", a=1, b=0)

    def test_si_no_evalua_la_rama_descartada(self):
        self.assertEqual(self.ev("si(b > 0, a / b, 0)", a=1, b=0), 0)


def _fw():
    return Framework(
        version=1, retos={"VD-1": "Calidad de los Servicios"},
        models={"TyD.VD-1-A": ValueModel(
            id="TyD.VD-1-A", measure="VD-1-A", name="ENS evitada", vd_id="VD-1",
            unit="MWh/año", questions=[Question("delta", "ENS evitada", "MWh/año")],
            formula="delta * P", prices={"P": "VD-1-A"})},
        prices={"VD-1-A": Price("VD-1-A", "ENS", 335000.0, "COP/MWh")},
        assignments=[Assignment("TyD.VD-1-A", "TyD")], reto_weights={})


class Marco(unittest.TestCase):
    def test_marco_valido_y_ida_y_vuelta(self):
        fw = _fw()
        self.assertEqual(validate(fw), [])
        self.assertEqual(framework_from_dict(json.loads(json.dumps(framework_to_dict(fw)))), fw)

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

    def test_divisores_admitidos(self):
        for formula in ("delta / 2", "delta / P", "delta / max(delta, 1)"):
            fw = _fw(); fw.models["TyD.VD-1-A"].formula = formula
            self.assertEqual(validate(fw), [], formula)


ana = Actor("ana")
luis = Actor("luis", can_approve=True)


class Versiones(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = FrameworkStore(Path(self.tmp.name))
        self.s.initialize(_fw(), luis)

    def test_ciclo_completo(self):
        d = self.s.create_draft(1, ana); f = self.s.load_draft(d)
        f.prices["VD-1-A"].value = 400000.0; self.s.save_draft(d, f, ana)
        self.s.propose(d, ana, "actualiza XM"); self.assertEqual(self.s.status(d), "propuesto")
        self.assertEqual(self.s.approve(d, luis), 2)
        self.assertEqual(self.s.load(1).prices["VD-1-A"].value, 335000.0)
        self.assertEqual(self.s.load(2).prices["VD-1-A"].value, 400000.0)
        self.assertEqual(self.s.active().version, 1)
        self.s.set_active(2, luis); self.assertEqual(self.s.active().version, 2)
        self.assertIn("actualiza XM", str(self.s.log()))
        self.assertIn("335000.0 -> 400000.0", str(self.s.log()))
        self.assertEqual(self.s.status(d), "publicado")
        with self.assertRaises(ValueError):
            self.s.save_draft(d, f, ana)

    def test_permisos(self):
        d = self.s.create_draft(1, luis); self.s.propose(d, luis, "x")
        with self.assertRaises(PermissionError): self.s.approve(d, luis)
        with self.assertRaises(PermissionError): self.s.approve(d, ana)
        with self.assertRaises(PermissionError): self.s.reject(d, ana, "no")
        with self.assertRaises(PermissionError): self.s.revert(1, ana, "x")
        with self.assertRaises(PermissionError): self.s.set_active(1, ana)

    def test_modificar_propuesta_vuelve_a_borrador(self):
        d = self.s.create_draft(1, ana); self.s.propose(d, ana, "x")
        self.s.save_draft(d, self.s.load_draft(d), ana)
        self.assertEqual(self.s.status(d), "borrador")
        with self.assertRaises(ValueError): self.s.approve(d, luis)

    def test_devolver_exige_comentario(self):
        d = self.s.create_draft(1, ana); self.s.propose(d, ana, "x")
        with self.assertRaises(ValueError): self.s.reject(d, luis, "")
        self.s.reject(d, luis, "falta fuente")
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

    def test_identificador_de_borrador_no_sale_de_la_carpeta(self):
        with self.assertRaises(ValueError): self.s.load_draft("../index")

    def test_indice_danado_o_ausente(self):
        (Path(self.tmp.name) / "index.json").write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError): self.s.active()
        with self.assertRaises(FileNotFoundError): FrameworkStore(Path(self.tmp.name) / "no").active()


def _motor():
    with contextlib.redirect_stdout(io.StringIO()):
        return ValueEngine(_cfg())


class SerieAnual(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = _motor()

    def _sc(self, **kw):
        return SubCriterionInput(id="x", label="x", type="monetizable", **kw)

    def test_serie_constante_igual_a_anualidad(self):
        a = self._sc(delta_annual=100.0, price_per_unit=1.0)
        b = self._sc(annual_series_cop=[100.0] * 150)
        for h in (1, 10, 40, None):
            self.assertAlmostEqual(self.e._calc_subcriterion(a, h), self.e._calc_subcriterion(b, h), places=6)

    def test_serie_rampa_y_serie_corta(self):
        s = self._sc(annual_series_cop=[0.0, 100.0])
        self.assertAlmostEqual(self.e._calc_subcriterion(s, 2), 100.0 / (1 + self.e.wacc) ** 2)
        with self.assertRaises(ValueError):
            self.e._calc_subcriterion(s, 3)

    def test_la_sensibilidad_de_beneficio_escala_la_serie(self):
        p = _make_project(drivers=[DriverInput(id="VD-1", reto="Calidad de los Servicios",
                          sub_criteria=[self._sc(annual_series_cop=[1e9] * 150)])])
        with contextlib.redirect_stdout(io.StringIO()):
            base = self.e.evaluate(p)["benefits_raw_COP"]
            r = SensitivityAnalyst(_cfg()).run_scenario([p], {"benefit_multiplier": 1.5}, "x")
        fila = r["comparison"][0]
        self.assertAlmostEqual(fila["delta_net_value"], 0.5 * base, delta=1.0)
        self.assertEqual(p.drivers[0].sub_criteria[0].annual_series_cop[0], 1e9)


class Adaptador(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = _motor()

    def vnt(self, drivers):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.e.evaluate(_make_project(drivers=drivers))["net_value_COP"]

    def _dos(self, formula):
        fw = _fw(); m = fw.models["TyD.VD-1-A"]
        m.questions = [Question("sin", "ENS sin", "MWh/año"), Question("con", "ENS con", "MWh/año", maximum=1000.0)]
        m.formula = formula
        return fw

    def test_modelo_lineal(self):
        d = build_drivers(_fw(), "TyD", {"VD-1-A": {"delta": 450.0}})
        sc = d[0].sub_criteria[0]
        self.assertEqual((sc.delta_annual, sc.price_per_unit, d[0].id), (450.0, 335000.0, "VD-1"))

    def test_pesos(self):
        fw = _fw(); fw.reto_weights = {"TyD": {"VD-1": 2.0}}; fw.assignments[0].weight = 0.5
        a = {"VD-1-A": {"delta": 450.0}}
        d = build_drivers(fw, "TyD", a)
        self.assertEqual((d[0].weight, d[0].sub_criteria[0].weight), (2.0, 0.5))
        self.assertAlmostEqual(self.vnt(d), self.vnt(build_drivers(_fw(), "TyD", a)), places=4)

    def test_cantidad_no_positiva_se_omite(self):
        self.assertEqual(build_drivers(_fw(), "TyD", {"VD-1-A": {"delta": 0.0}}), [])

    def test_formula_de_dos_preguntas(self):
        d = build_drivers(self._dos("(sin - con) * P"), "TyD", {"VD-1-A": {"sin": 500, "con": 50}})
        sc = d[0].sub_criteria[0]
        self.assertEqual(sc.delta_annual * sc.price_per_unit, 150750000)

    def test_formula_con_anio(self):
        d = build_drivers(self._dos("(sin - con) * P * min(anio, 5) / 5"), "TyD",
                          {"VD-1-A": {"sin": 500, "con": 50}})
        serie = d[0].sub_criteria[0].annual_series_cop
        self.assertEqual((len(serie), serie[0], serie[9]), (150, 30150000.0, 150750000.0))

    def test_respuestas_invalidas(self):
        fw = self._dos("(sin - con) * P")
        for resp, clave in (({"sin": 500}, "con"), ({"sin": 500, "con": 2000}, "con"),
                            ({"sin": -1, "con": 0}, "sin"), ({"sin": 1, "con": 0, "otra": 1}, "otra"),
                            ({"sin": float("nan"), "con": 0}, "sin")):
            with self.assertRaises(ValueError) as c:
                build_drivers(fw, "TyD", {"VD-1-A": resp})
            self.assertIn(clave, str(c.exception))

    def test_medida_sin_modelo(self):
        with self.assertRaises(ValueError) as c:
            build_drivers(_fw(), "Gas", {"VD-1-A": {"delta": 1}})
        self.assertIn("VD-1-A", str(c.exception))

    def test_calificacion_como_hoy(self):
        self.assertEqual(build_drivers(_fw(), "TyD", {"VD-1-A": {"delta": 3}}, "concept_rating"), [])
        d = build_drivers(_fw(), "TyD", {"VD-1-A": {"delta": 7}}, "concept_rating")
        self.assertEqual(d[0].sub_criteria[0].type, "concept_rating")


def _catalogo():
    """Catalogo vigente del asistente: el de config.json sobre el del codigo."""
    with contextlib.redirect_stdout(io.StringIO()):
        apply_bu_driver_config(_cfg())
    return BU_DRIVER_CONFIG


class Migracion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = _motor()
        cls.cat = _catalogo()
        cls.fw = migrate_catalog(cls.cat, catalog_retos(cls.cat))

    def vnt(self, bu, drivers):
        p = _make_project(bu="TyD" if bu == "Todos" else bu, drivers=drivers)
        with contextlib.redirect_stdout(io.StringIO()):
            return self.e.evaluate(p)["net_value_COP"]

    def test_equivalencia_de_los_36(self):
        self.assertEqual(len(self.fw.models), 36)
        self.assertEqual(validate(self.fw), [])
        for bu, d in self.cat.items():
            for code, info in d["sub_criteria"].items():
                for met in ("driver_based", "asset_aware", "concept_rating"):
                    q = 7.0 if met == "concept_rating" else 123.45
                    viejo = legacy_drivers({code: info}, {code: q}, met)
                    nuevo = build_drivers(self.fw, bu, {code: {"delta": q}}, met)
                    self.assertEqual(self.vnt(bu, viejo), self.vnt(bu, nuevo), (bu, code, met))

    def test_equivalencia_con_todos_los_indicadores_juntos(self):
        for bu, d in self.cat.items():
            codes = list(d["sub_criteria"])
            r = {c: 10.0 + i for i, c in enumerate(codes)}
            viejo = legacy_drivers(d["sub_criteria"], r, "driver_based")
            nuevo = build_drivers(self.fw, bu, {c: {"delta": v} for c, v in r.items()})
            self.assertEqual([(x.id, x.reto, [s.id for s in x.sub_criteria]) for x in viejo],
                             [(x.id, x.reto, [s.id for s in x.sub_criteria]) for x in nuevo], bu)
            self.assertEqual(self.vnt(bu, viejo), self.vnt(bu, nuevo), bu)

    def test_la_version_1_en_disco_es_la_migracion_del_catalogo(self):
        guardada = FrameworkStore(Path(__file__).parent / "value_framework").load(1)
        self.assertEqual(guardada, self.fw)


class VersionUsada(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = _motor()

    def proyecto(self, pid="P1", version=1, answers=None, **kw):
        answers = {"VD-1-A": {"delta": 450.0}} if answers is None else answers
        p = _make_project(pid=pid, drivers=build_drivers(_fw(), "TyD", answers), **kw)
        p.framework_version, p.value_answers, p.value_methodology = version, answers, "driver_based"
        return p

    def caro(self):
        fw = _fw(); fw.version = 2; fw.prices["VD-1-A"].value = 670000.0
        return fw

    def ev(self, p):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.e.evaluate(p)

    def test_la_evaluacion_informa_la_version(self):
        self.assertEqual(self.ev(self.proyecto(version=3))["framework_version"], 3)

    def test_optimizadores_no_mezclan_versiones(self):
        mezcla = [self.proyecto("A", 1), self.proyecto("B", 2)]
        periodos = [ResourcePeriod(year=2026, budget_COP=1e12)]
        with contextlib.redirect_stdout(io.StringIO()):
            for llamada in (lambda ps: EnterpriseOptimizer(config=_cfg()).optimize(ps, periodos, base_year=2026),
                            lambda ps: PortfolioOptimizer(_cfg()).optimize(ps, periodos, base_year=2026)):
                with self.assertRaises(ValueError) as c:
                    llamada(mezcla)
                self.assertIn("A", str(c.exception)); self.assertIn("B", str(c.exception))
                llamada([self.proyecto("A", 1), self.proyecto("B", 0)])

    def test_recalcular_no_toca_el_original(self):
        p = self.proyecto()
        antes = self.ev(p)["net_value_COP"]
        n = rebuild(p, self.caro())
        self.assertGreater(self.ev(n)["net_value_COP"], antes)
        self.assertEqual((n.framework_version, p.framework_version), (2, 1))
        self.assertEqual(self.ev(p)["net_value_COP"], antes)

    def test_respuesta_a_medida_inexistente(self):
        p = self.proyecto(); p.value_answers = {"VD-9-Z": {"delta": 1.0}}
        with self.assertRaises(ValueError) as c:
            rebuild(p, self.caro())
        self.assertIn("VD-9-Z", str(c.exception))

    def test_sin_respuestas_guardadas_no_borra_beneficios(self):
        p = self.proyecto(); p.value_answers = {}
        with self.assertRaises(ValueError):
            rebuild(p, self.caro())

    def test_monto_anual_fijo_no_cambia_con_el_precio(self):
        p = self.proyecto(); p.value_fixed_cop = {"VD-1-A": 450.0 * 335000.0}
        sc = rebuild(p, self.caro()).drivers[0].sub_criteria[0]
        self.assertAlmostEqual(sc.delta_annual * sc.price_per_unit, 450.0 * 335000.0, places=3)

    def test_comparar_versiones(self):
        malo = self.proyecto("M"); malo.value_answers = {"VD-9-Z": {"delta": 1.0}}
        filas = compare_versions([self.proyecto("A"), malo], _fw(), self.caro(), self.e)
        a, m = filas
        self.assertGreater(a["delta_COP"], 0); self.assertEqual(a["error"], "")
        self.assertIn("VD-9-Z", m["error"]); self.assertIsNone(m["delta_COP"])


CSV = ("project_id,name,business_unit,capex_2026,delta_ens,delta_opex\n"
       "T1,Proyecto uno,TyD,5000,100,250000000\n"
       "G1,Proyecto gas,Gas,3000,10,0\n").encode("utf-8")


class Interruptor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = _catalogo()
        cls.fw = migrate_catalog(cls.cat, catalog_retos(cls.cat))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def cargar(self, enabled):
        cfg = _cfg(); cfg["value_framework"] = {"enabled": enabled, "path": "value_framework"}
        with contextlib.redirect_stdout(io.StringIO()):
            return PortfolioLoader(cfg).from_bytes(CSV, "p.csv")

    def test_apagado_por_defecto_y_encendido_en_esta_instalacion(self):
        # el codigo sigue apagado por defecto; el usuario autorizo encender config.json (D-31)
        self.assertIs(DEFAULT_CONFIG["value_framework"]["enabled"], False)
        raiz = Path(__file__).parent
        self.assertIs(json.loads((raiz / "config.json").read_text(encoding="utf-8"))
                      ["value_framework"]["enabled"], True)

    def test_apagado_no_cambia_nada(self):
        self.assertIsNone(active_framework({"value_framework": {"enabled": False}}, Path(".")))
        self.assertIsNone(active_framework({}, Path(".")))

    def test_encendido_lee_la_version_vigente(self):
        fw = active_framework({"value_framework": {"enabled": True, "path": "value_framework"}},
                              Path(__file__).parent)
        self.assertEqual(fw.version, 1)

    def test_encendido_sin_archivos_falla(self):
        cfg = {"value_framework": {"enabled": True, "path": "no_existe"}}
        with self.assertRaises((FileNotFoundError, ValueError)):
            active_framework(cfg, Path(self.tmp.name))

    def test_indice_danado_falla(self):
        d = Path(self.tmp.name) / "vf"; d.mkdir(); (d / "index.json").write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            active_framework({"value_framework": {"enabled": True, "path": "vf"}}, Path(self.tmp.name))

    def test_interruptor_que_no_es_booleano_falla(self):
        with self.assertRaises(ValueError):
            active_framework({"value_framework": {"enabled": "false"}}, Path("."))

    def test_precios_del_asistente_salen_del_marco(self):
        fw = migrate_catalog(self.cat, catalog_retos(self.cat))
        fw.prices[fw.models["TyD.VD-1-A"].prices["P"]].value = 400000.0
        cat = copy.deepcopy(self.cat)
        apply_prices(fw, cat)
        self.assertEqual(cat["TyD"]["sub_criteria"]["VD-1-A"]["price_COP"], 400000.0)
        self.assertEqual(self.cat["TyD"]["sub_criteria"]["VD-1-A"]["price_COP"], 335000.0)

    def test_opex_se_convierte_de_cop_a_millones(self):
        r, errores = import_answers("TyD", {"delta_opex": 250_000_000.0}, self.fw)
        self.assertEqual((r, errores), ({"VD-2-A": {"delta": 250.0}}, []))

    def test_agua_admite_las_dos_grafias(self):
        r, errores = import_answers("AyA", {"delta_agua": 7.0, "delta_conex": 3.0}, self.fw)
        self.assertEqual((r, errores), ({"VD-1-C": {"delta": 7.0}, "VD-3-B": {"delta": 3.0}}, []))

    def test_unidad_incompatible_o_medida_ausente_se_rechaza(self):
        r, errores = import_answers("Gas", {"delta_ens": 10.0}, self.fw)
        self.assertEqual(r, {}); self.assertIn("delta_ens", errores[0])
        fw = migrate_catalog(self.cat, catalog_retos(self.cat))
        fw.models["TyD.VD-1-A"].unit = "GWh/año"
        r, errores = import_answers("TyD", {"delta_ens": 10.0}, fw)
        self.assertEqual(r, {}); self.assertIn("GWh", errores[0])

    def test_importar_apagado_reproduce_lo_actual(self):
        proyectos, _ = self.cargar(False)
        sc = {s.id: s for d in proyectos[0].drivers for s in d.sub_criteria}
        self.assertEqual((sc["VD-2-A"].delta_annual, proyectos[0].framework_version), (250000000.0, 0))

    def test_importar_encendido_usa_el_marco_y_avisa(self):
        proyectos, reporte = self.cargar(True)
        t1, g1 = proyectos
        sc = {s.id: s for d in t1.drivers for s in d.sub_criteria}
        self.assertEqual((sc["VD-2-A"].delta_annual, sc["VD-2-A"].price_per_unit), (250.0, 1000000.0))
        self.assertEqual(t1.framework_version, 1)
        self.assertEqual(t1.value_answers["VD-1-A"], {"delta": 100.0})
        self.assertEqual(g1.drivers, [])
        self.assertTrue(any("G1" in w and "delta_ens" in w for w in reporte["warnings"]))

    def test_informe_de_diferencias_de_importacion(self):
        ruta = Path(self.tmp.name) / "p.csv"; ruta.write_bytes(CSV)
        with contextlib.redirect_stdout(io.StringIO()):
            filas = compare_import(ruta, _cfg(), self.fw)
        f = {x["project_id"]: x for x in filas}
        # T&D: la conversion COP -> MM COP deja el mismo valor que hoy
        self.assertAlmostEqual(f["T1"]["delta_COP"], 0.0, delta=1.0)
        # Gas no tiene VD-1-A: hoy se valora como ENS de T&D; con la biblioteca no entra
        self.assertLess(f["G1"]["delta_COP"], 0)
        self.assertTrue(f["G1"]["avisos"])


class RevisionFinal(unittest.TestCase):
    def test_apply_prices_no_modifica_el_config(self):
        cfg = _cfg()
        with contextlib.redirect_stdout(io.StringIO()):
            apply_bu_driver_config(cfg)
        self.addCleanup(apply_bu_driver_config, _cfg())
        antes = copy.deepcopy(cfg["bu_driver_config"])
        fw = migrate_catalog(BU_DRIVER_CONFIG, catalog_retos(BU_DRIVER_CONFIG))
        fw.prices[fw.models["TyD.VD-1-A"].prices["P"]].value = 999999.0
        apply_prices(fw)
        self.assertEqual(BU_DRIVER_CONFIG["TyD"]["sub_criteria"]["VD-1-A"]["price_COP"], 999999.0)
        self.assertEqual(cfg["bu_driver_config"], antes)

    def test_validar_muchas_listas_no_cuelga(self):
        fw = _fw(); m = fw.models["TyD.VD-1-A"]
        m.questions = [Question(f"q{i}", "q", "u", kind="list",
                                options={str(j): float(j) for j in range(10)}) for i in range(10)]
        m.formula = " + ".join(f"q{i}" for i in range(10)) + " * P"
        inicio = time.perf_counter()
        self.assertEqual(validate(fw), [])
        self.assertLess(time.perf_counter() - inicio, 5.0)

    def test_exponente_que_puede_ser_negativo_exige_base_distinta_de_cero(self):
        for formula in ("P * (delta - 5) ** -1", "P * (delta - 5) ** (0 - 2)", "P * delta ** (delta - 3)"):
            fw = _fw(); fw.models["TyD.VD-1-A"].formula = formula
            self.assertTrue(any("divisor" in e for e in validate(fw)), (formula, validate(fw)))
        for formula in ("delta * P * 1.02 ** anio", "delta * P * (1 + delta) ** anio",
                        "delta * P * (delta - 5) ** 2", "delta * P * 2 ** -1", "P * max(delta, 1) ** -1"):
            fw = _fw(); fw.models["TyD.VD-1-A"].formula = formula
            self.assertEqual(validate(fw), [], formula)

    def test_el_plan_guardado_registra_la_version_del_marco(self):
        p = _make_project("A", drivers=build_drivers(_fw(), "TyD", {"VD-1-A": {"delta": 450.0}}))
        p.framework_version = 3
        with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
            ruta = str(Path(t) / "planes.json")
            r = EnterpriseOptimizer(config=_cfg()).optimize(
                [p], [ResourcePeriod(year=2026, budget_COP=1e12)], base_year=2026)
            almacen = PlanVersionStore(ruta)
            a = almacen.save_version(r, "PAI", "ana")
            b = almacen.save_draft([p], "PAI", "ana")
            leidas = {v.version_id: v for v in PlanVersionStore(ruta).list_versions()}
        for v in (a, b):
            self.assertEqual(leidas[v.version_id].framework_versions, [3])

    def test_los_borradores_del_marco_no_entran_al_repositorio(self):
        r = subprocess.run(["git", "check-ignore", "-q", "value_framework/drafts/abc123abc123.json"],
                           cwd=Path(__file__).parent)
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
