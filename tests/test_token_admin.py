import logging
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask

import config
from services.token_admin import autorizado


class TokenAdmin(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)

        @app.route("/x")
        def x():
            from flask import request
            return ("ok", 200) if autorizado(request.args.get("token", "")) else ("no", 401)

        self.c = app.test_client()
        self._parches = []

    def poner(self, actual="nuevo", anterior="", prueba=""):
        for nombre, valor in (("API_TOKEN", actual), ("API_TOKEN_ANTERIOR", anterior), ("TEST_TOKEN", prueba)):
            p = mock.patch.object(config, nombre, valor)
            p.start()
            self.addCleanup(p.stop)

    def test_sin_la_variable_nueva_se_comporta_como_hasta_ahora(self):
        self.poner(actual="viejo")
        self.assertEqual(self.c.get("/x?token=viejo").status_code, 200)
        self.assertEqual(self.c.get("/x?token=otro").status_code, 401)
        self.assertEqual(self.c.get("/x").status_code, 401)

    def test_acepta_el_anterior_y_el_actual_a_la_vez(self):
        self.poner(actual="nuevo", anterior="viejo")
        self.assertEqual(self.c.get("/x?token=nuevo").status_code, 200)
        self.assertEqual(self.c.get("/x?token=viejo").status_code, 200)

    def test_por_cabecera(self):
        self.poner(actual="nuevo")
        self.assertEqual(self.c.get("/x", headers={"X-Admin-Token": "nuevo"}).status_code, 200)
        self.assertEqual(self.c.get("/x", headers={"X-Admin-Token": "malo"}).status_code, 401)

    def test_sin_test_token_no_hay_token_de_prueba(self):
        self.poner(actual="nuevo", prueba="")
        self.assertEqual(self.c.get("/x?token=test1234").status_code, 401)
        self.assertEqual(self.c.get("/x?token=").status_code, 401)

    def test_token_vacio_nunca_vale_aunque_las_variables_esten_vacias(self):
        self.poner(actual="", anterior="", prueba="")
        self.assertEqual(self.c.get("/x?token=").status_code, 401)
        self.assertEqual(self.c.get("/x", headers={"X-Admin-Token": ""}).status_code, 401)

    def test_el_test_token_sigue_valiendo_si_esta_puesto(self):
        self.poner(actual="nuevo", prueba="pruebas")
        self.assertEqual(self.c.get("/x?token=pruebas").status_code, 200)

    def test_el_log_dice_cual_se_uso_pero_nunca_el_valor(self):
        self.poner(actual="nuevo", anterior="viejo-secreto")
        with self.assertLogs("services.token_admin", level="INFO") as cap:
            self.c.get("/x?token=viejo-secreto")
            self.c.get("/x", headers={"X-Admin-Token": "nuevo"})
        texto = " ".join(cap.output)
        self.assertIn("anterior (por consulta)", texto)
        self.assertIn("actual (por cabecera)", texto)
        self.assertNotIn("viejo-secreto", texto)
        self.assertNotIn("nuevo", texto.replace("nuevo (", "").replace("actual", ""))   # el valor «nuevo» no aparece


if __name__ == "__main__":
    unittest.main()
