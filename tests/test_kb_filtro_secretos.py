"""El filtro anti-secretos de la base de conocimiento vale para TODOS los tipos (el teléfono admite teléfonos y correos, pero nunca PIN, códigos ni claves)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask

import mobile_operativa
import mobile_routes
from services import accesos, limites
from services import operativa_kb as kb

TIPOS = ("tarea", "faq", "telefono", "escalado", "proceso", "sistema")
SECRETOS = [
    "Para entrar al portal marca 130773# y luego sube.",
    "El PIN es 1379 para el administrador.",
    "El código del portal es A1B2C3 y no se comparte.",
    "La clave del wifi: Cala2025x",
    "Usa Bearer abc123 para llamar a la API.",
    "Enlace: https://hostal-pdf-extractor.onrender.com/check-in?token=abcdef123456 para el huésped.",
    "Panel: https://ejemplo.com/panel?api_key=xyz98765",
    "Token: " + "a" * 40,
]
LIMPIOS = ["Revisar las llegadas del día y comprobar que el parte consta como completado.", "El check-in empieza a las 15:00 y el check-out termina a las 12:00.",
           "Si el huésped no puede entrar, llama a Ione.", "El código lo ve el huésped alojado en su tarjeta del enlace de check-in."]


def datos(tipo, contenido, titulo="Entrada de prueba"):
    d = {"tipo": tipo, "titulo": titulo, "contenido": contenido, "estado": "borrador"}
    if tipo == "sistema":
        d["perfiles"] = ["propietario"]
    return d


class Filtro(unittest.TestCase):
    def test_todos_los_tipos_rechazan_secretos(self):
        for tipo in TIPOS:
            for texto in SECRETOS:
                with self.assertRaises(kb.ErrorKB, msg=f"{tipo}: {texto}"):
                    kb.validar(datos(tipo, texto))

    def test_el_secreto_en_el_titulo_o_las_etiquetas_tambien(self):
        for tipo in TIPOS:
            with self.assertRaises(kb.ErrorKB):
                kb.validar(datos(tipo, "texto normal y limpio", titulo="Portal 130773"))
            with self.assertRaises(kb.ErrorKB):
                kb.validar({**datos(tipo, "texto normal y limpio"), "etiquetas": ["pin 1379"]})

    def test_el_texto_normal_pasa_en_todos_los_tipos(self):
        for tipo in TIPOS:
            for texto in LIMPIOS:
                self.assertEqual(kb.validar(datos(tipo, texto))["tipo"], tipo)

    def test_solo_telefono_admite_telefonos_y_correos(self):
        proveedor = "Fontanero Pérez: +34600111222 o fontanero@example.com, de 9 a 18."
        self.assertEqual(kb.validar(datos("telefono", proveedor))["tipo"], "telefono")
        for tipo in ("tarea", "faq", "escalado", "proceso", "sistema"):
            with self.assertRaises(kb.ErrorKB, msg=tipo):
                kb.validar(datos(tipo, proveedor))

    def test_telefono_sigue_sin_admitir_pin_codigos_ni_claves(self):
        for texto in SECRETOS:
            with self.assertRaises(kb.ErrorKB, msg=texto):
                kb.validar(datos("telefono", "Fontanero +34600111222. " + texto))

    def test_valor_real_de_una_variable_secreta(self):
        with mock.patch.dict(os.environ, {"API_TOKEN": "SecretoRaro"}):
            for tipo in TIPOS:
                with self.assertRaises(kb.ErrorKB, msg=tipo):
                    kb.validar(datos(tipo, "Se usa secretoraro para entrar"))

    def test_mensaje_claro(self):
        with self.assertRaises(kb.ErrorKB) as c:
            kb.validar(datos("tarea", "El PIN es 1379"))
        self.assertIn("no se puede guardar", str(c.exception))
        self.assertIn("PIN", str(c.exception))


class Doc:
    def __init__(self, a, k): self.a, self.id = a, k
    def set(self, d): self.a[self.id] = dict(d)
    def to_dict(self): return dict(self.a[self.id])


class Col:
    def __init__(self, a): self.a = a
    def document(self, k): return Doc(self.a, k)
    def stream(self): return [Doc(self.a, k) for k in list(self.a)]


class Db:
    def __init__(self): self.a = {}
    def collection(self, n): return Col(self.a)


class Ruta(unittest.TestCase):
    def setUp(self):
        limites._eventos.clear()
        self.db = Db()
        kb.olvidar_cache()
        app = Flask(__name__)
        app.register_blueprint(mobile_routes.mobile_bp)
        app.register_blueprint(mobile_operativa.operativa_bp)
        self.c = app.test_client()
        self.h = {"Authorization": "Bearer " + accesos.crear_sesion("propietario", "Ione")}
        for o, n, v in ((kb.config, "db", self.db), (mobile_routes, "ACCESO_PINS_ANTIGUOS", False)):
            p = mock.patch.object(o, n, v)
            p.start()
            self.addCleanup(p.stop)

    def test_crear_y_editar_con_secreto_se_rechaza_en_todos_los_tipos(self):
        for tipo in ("tarea", "faq", "telefono", "escalado", "proceso"):
            r = self.c.post("/mobile/operativa/kb", json=datos(tipo, "El PIN es 1379"), headers=self.h)
            self.assertEqual(r.status_code, 400, tipo)
        self.assertEqual(self.db.a, {})
        ok = self.c.post("/mobile/operativa/kb", json=datos("faq", "Texto limpio sobre el parking."), headers=self.h).get_json()
        r = self.c.post("/mobile/operativa/kb", json={**datos("faq", "Ahora lleva PIN 1379"), "id": ok["id"]}, headers=self.h)
        self.assertEqual(r.status_code, 400)
        self.assertIn("limpio", self.db.a[ok["id"]]["contenido"])   # no se sobrescribió

    def test_las_ya_guardadas_se_revisan_en_solo_lectura_sin_tocarlas(self):
        self.db.a["vieja"] = {"tipo": "faq", "titulo": "Portal", "contenido": "El portal es 130773#", "etiquetas": [], "estado": "aprobado", "propiedad": ""}
        self.db.a["buena"] = {"tipo": "telefono", "titulo": "Fontanero", "contenido": "+34600111222", "etiquetas": [], "estado": "aprobado", "propiedad": ""}
        antes = {k: dict(v) for k, v in self.db.a.items()}
        d = self.c.get("/mobile/operativa/kb", headers=self.h).get_json()
        self.assertEqual(list(d["sospechosas"]), ["vieja"])
        self.assertEqual(self.db.a, antes)


if __name__ == "__main__":
    unittest.main()
