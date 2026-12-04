"""Pruebas de la biblioteca de valor (entrega 1)."""
import copy, io, json, contextlib, tempfile, unittest
from pathlib import Path

from epm_formulas import compile_formula, FormulaError
from epm_value_library import (Assignment, Framework, Price, Question,
                               ValueModel, framework_from_dict, framework_to_dict, validate)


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


if __name__ == "__main__":
    unittest.main()
