"""Pruebas de la biblioteca de valor (entrega 1)."""
import copy, io, json, contextlib, tempfile, unittest
from pathlib import Path

from epm_formulas import compile_formula, FormulaError


class Formulas(unittest.TestCase):
    def ev(self, text, **v):
        return compile_formula(text, set(v)).evaluate(v)

    def test_operaciones_y_funciones(self):
        self.assertEqual(self.ev("(a - b) * P", a=500, b=50, P=335000), 150750000)
        self.assertEqual(self.ev("si(a > 10, a, 0) + max(a, 3) + min(a, 3) + abs(-a)", a=5), 18)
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


if __name__ == "__main__":
    unittest.main()
