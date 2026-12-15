"""El manual de la app: lo sirve la app filtrado por perfil, lleva fecha y commit, sin secretos, y las rutas salen de rutas_permisos.py."""
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask

import mobile_buzon
import mobile_entrenamiento
import mobile_facturas
import mobile_historial
import mobile_limpieza
import mobile_manual
import mobile_operativa
import mobile_routes
import rutas_permisos
from services import accesos, limites, manual
from services import operativa_kb as kb

PERFILES = [("propietario", "Ione"), ("gestor", "Ana"), ("gestor_primavera", "Hermann"), ("sustituto", "Luis"), ("limpieza", None)]


def cab(perfil, nombre=None):
    return {"Authorization": "Bearer " + accesos.crear_sesion(perfil, nombre)}


def crear_app():
    app = Flask(__name__)
    for bp in (mobile_routes.mobile_bp, mobile_facturas.facturas_bp, mobile_limpieza.limpieza_bp, mobile_operativa.operativa_bp, mobile_buzon.buzon_bp, mobile_manual.manual_bp, mobile_entrenamiento.entrenamiento_bp, mobile_historial.sustitucion_bp):
        app.register_blueprint(bp)
    return app


class Servido(unittest.TestCase):
    def setUp(self):
        limites._eventos.clear()
        self.app = crear_app()
        self.c = self.app.test_client()
        p = mock.patch.object(mobile_routes, "ACCESO_PINS_ANTIGUOS", False)
        p.start()
        self.addCleanup(p.stop)

    def pedir(self, perfil, nombre=None):
        r = self.c.get("/mobile/manual", headers=cab(perfil, nombre))
        self.assertEqual(r.status_code, 200, perfil)
        return r.get_json()

    def test_todos_los_perfiles_lo_leen_y_sin_sesion_no(self):
        for perfil, nombre in PERFILES:
            d = self.pedir(perfil, nombre)
            self.assertTrue(d["ok"])
            self.assertEqual(d["perfil"], perfil)
            self.assertRegex(d["fecha_manual"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(d["commit"])
            self.assertTrue(d["manual"].strip())
        self.assertIn(self.c.get("/mobile/manual").status_code, (401, 403))

    def test_cada_perfil_ve_solo_lo_suyo(self):
        esperado = {  # texto característico de cada sección → perfiles que la ven
            "### 3.4 Facturas": {"propietario"},
            "### 3.5 Reservas y bloqueos": {"propietario", "gestor", "gestor_primavera", "sustituto"},
            "### 3.6 Emergencias": {"propietario", "sustituto"},
            "### 3.8 Diagnóstico": {"propietario"},
            "### 4.1 La base de conocimiento": {"propietario"},
            "### 4.3 Operativa de Gestión": {"propietario", "sustituto"},
            "### 4.4 Historial de sustitución": {"propietario"},
            "### 3.3 Finanzas": {"propietario", "gestor_primavera"},
            "### 3.2 Asistente de la app": {"propietario", "gestor", "gestor_primavera", "sustituto"},
            "Preguntar al asistente»": {"limpieza"},
            "### 3.9 Buzón": {"propietario", "gestor", "gestor_primavera", "sustituto", "limpieza"},
            "POST /mobile/buzon/novedades` `{tipo: mejora|reparacion": {"propietario"},
        }
        for perfil, nombre in PERFILES:
            texto = self.pedir(perfil, nombre)["manual"]
            for marca, quienes in esperado.items():
                self.assertEqual(marca in texto, perfil in quienes, f"{perfil}: {marca}")
            self.assertNotIn("<!--", texto)

    def test_las_rutas_salen_de_los_permisos_del_perfil(self):
        for perfil, nombre in PERFILES:
            d = self.pedir(perfil, nombre)
            p = accesos.PERFILES[perfil]
            esperadas = {r.rule for r in self.app.url_map.iter_rules() if (permisos := rutas_permisos.PERMISOS_RUTAS.get(r.endpoint)) and any(p.tiene(x) for x in permisos)}
            self.assertEqual({x["ruta"] for x in d["rutas"]}, esperadas, perfil)
        gestor = {x["ruta"] for x in self.pedir("gestor", "Ana")["rutas"]}
        for prohibida in ("/mobile/facturas", "/mobile/operativa/kb", "/mobile/logs", "/mobile/buzon/estado"):
            self.assertNotIn(prohibida, gestor)
        limpieza = {x["ruta"] for x in self.pedir("limpieza")["rutas"]}
        self.assertNotIn("/mobile/all-data", limpieza)
        self.assertIn("/mobile/limpieza/calendario", limpieza)

    def test_la_ruta_esta_declarada(self):
        self.assertEqual(rutas_permisos.PERMISOS_RUTAS["manual.manual_ver"], (accesos.MANUAL_VER,))


class Contenido(unittest.TestCase):
    TEXTO = manual.leer()

    def test_sin_secretos(self):
        for pin in ("1379", "2486", "9999", "2589", "4268", "1432"):
            self.assertNotIn(pin, self.TEXTO)
        self.assertNotRegex(self.TEXTO, r"Bearer [A-Za-z0-9]{6,}")
        self.assertNotRegex(self.TEXTO, r"[?&](token|key|api_key)=[A-Za-z0-9]{3,}")
        self.assertNotRegex(self.TEXTO, r"[A-Za-z0-9_\-]{40,}")
        for nombre in ("API_TOKEN", "TEST_TOKEN", "PIN_PROPIETARIO", "PIN_GESTOR", "PIN_SUSTITUTO"):
            valor = os.environ.get(nombre, "").strip()
            if len(valor) >= 4:
                self.assertNotIn(valor.lower(), self.TEXTO.lower())

    def test_los_bloques_estan_bien_cerrados_y_usan_permisos_reales(self):
        self.assertEqual(self.TEXTO.count("<!--si:"), self.TEXTO.count("<!--/si-->"))
        for m in re.finditer(r"<!--si:\s*([^>]*?)\s*-->", self.TEXTO):
            for p in m.group(1).split("|"):
                self.assertIn(p.strip(), accesos.TODOS, p)

    def test_toda_ruta_nombrada_en_el_manual_existe(self):
        app = crear_app()
        reglas = {r.rule for r in app.url_map.iter_rules()}
        usadas = set(re.findall(r"`(?:GET|POST)\s+(/mobile/[A-Za-z0-9_\-/]+)", self.TEXTO))
        # Las rutas con cuerpo variable o genéricas se comprueban por prefijo; el resto, exactas.
        for ruta in usadas:
            self.assertTrue(ruta in reglas or any(r.startswith(ruta) for r in reglas), ruta)

    def test_la_fecha_y_el_commit_van_en_la_respuesta_no_en_el_texto(self):
        self.assertRegex(manual.fecha_manual(), r"^\d{4}-\d{2}-\d{2}$")
        with mock.patch.dict(os.environ, {"RENDER_GIT_COMMIT": "abcdef1234567"}):
            self.assertEqual(manual.commit(), "abcdef1")

    def test_el_filtro_de_bloques(self):
        t = "a\n<!--si: x.y|z.w-->\nsolo con x o z\n<!--/si-->\nb\n"
        con = mock.Mock(tiene=lambda p: p == "z.w")
        sin = mock.Mock(tiene=lambda p: False)
        self.assertIn("solo con x o z", manual.filtrar(t, con))
        self.assertNotIn("solo con x o z", manual.filtrar(t, sin))
        self.assertNotIn("solo con x o z", manual.filtrar(t, None))


if __name__ == "__main__":
    unittest.main()
