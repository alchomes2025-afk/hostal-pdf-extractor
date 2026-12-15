"""Buzón de sugerencias e incidencias: permisos por perfil, cada perfil ve solo lo suyo, topes, sin datos sensibles y aviso sin texto."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask

import mobile_buzon
import mobile_routes
import rutas_permisos
from services import accesos, buzon, limites


class Doc:
    def __init__(self, a, k): self.a, self.id = a, k
    def set(self, d): self.a[self.id] = dict(d)
    def update(self, d): self.a[self.id].update(d)
    def get(self): return self
    @property
    def exists(self): return self.id in self.a
    def to_dict(self): return dict(self.a[self.id])


class Col:
    def __init__(self, a): self.a = a
    def document(self, k): return Doc(self.a, k)
    def stream(self): return [Doc(self.a, k) for k in list(self.a)]


class Db:
    def __init__(self): self.a = {}
    def collection(self, n): return Col(self.a)


def cab(perfil, nombre=None):
    return {"Authorization": "Bearer " + accesos.crear_sesion(perfil, nombre)}


PERFILES = [("propietario", "Ione"), ("gestor", "Ana"), ("gestor_primavera", "Hermann"), ("sustituto", "Luis"), ("limpieza", None)]
OK = {"tipo": "fallo", "texto": "El botón de guardar no responde en el calendario", "pantalla": "Calendario"}


class Base(unittest.TestCase):
    def setUp(self):
        limites._eventos.clear()
        buzon._envios.clear()
        self.db = Db()
        app = Flask(__name__)
        app.register_blueprint(mobile_routes.mobile_bp)
        app.register_blueprint(mobile_buzon.buzon_bp)
        self.c = app.test_client()
        self.avisos = []
        for o, n, v in ((buzon.config, "db", self.db), (buzon, "_avisar", lambda perfil, tipo: self.avisos.append((perfil.id, tipo)))):
            p = mock.patch.object(o, n, v)
            p.start()
            self.addCleanup(p.stop)

    def dejar(self, perfil, nombre=None, datos=None):
        return self.c.post("/mobile/buzon", json=datos or OK, headers=cab(perfil, nombre))


class Permisos(Base):
    def test_todos_los_perfiles_pueden_dejar_y_ver_lo_suyo(self):
        for perfil, nombre in PERFILES:
            r = self.dejar(perfil, nombre)
            self.assertEqual(r.status_code, 200, perfil)
            lista = self.c.get("/mobile/buzon", headers=cab(perfil, nombre)).get_json()
            self.assertEqual(len(lista["entradas"]), 1, perfil)
            self.assertEqual(lista["puede_gestionar"], perfil == "propietario")

    def test_sin_sesion_no_entra(self):
        self.assertIn(self.c.post("/mobile/buzon", json=OK).status_code, (401, 403))
        self.assertIn(self.c.get("/mobile/buzon").status_code, (401, 403))

    def test_solo_el_propietario_gestiona(self):
        doc = self.dejar("gestor", "Ana").get_json()["id"]
        for perfil, nombre in PERFILES[1:]:
            r = self.c.post("/mobile/buzon/estado", json={"id": doc, "estado": "hecho"}, headers=cab(perfil, nombre))
            self.assertEqual(r.status_code, 403, perfil)
        self.assertEqual(self.db.a[doc]["estado"], "nuevo")
        r = self.c.post("/mobile/buzon/estado", json={"id": doc, "estado": "en_curso", "respuesta": "Lo miramos esta semana"}, headers=cab("propietario", "Ione"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.db.a[doc]["estado"], "en_curso")
        self.assertEqual(self.db.a[doc]["respondido_por"], "Ione")

    def test_las_rutas_estan_declaradas(self):
        self.assertEqual(rutas_permisos.PERMISOS_RUTAS["buzon.buzon_crear"], (accesos.BUZON_ENVIAR,))
        self.assertEqual(rutas_permisos.PERMISOS_RUTAS["buzon.buzon_listar"], (accesos.BUZON_ENVIAR,))
        self.assertEqual(rutas_permisos.PERMISOS_RUTAS["buzon.buzon_estado"], (accesos.BUZON_GESTIONAR,))


class Visibilidad(Base):
    def test_cada_perfil_ve_solo_lo_suyo_y_el_propietario_todo(self):
        for perfil, nombre in PERFILES:
            self.dejar(perfil, nombre, {**OK, "texto": f"Entrada de {perfil} para probar"})
        for perfil, nombre in PERFILES:
            lista = self.c.get("/mobile/buzon?todas=1", headers=cab(perfil, nombre)).get_json()
            if perfil == "propietario":
                self.assertEqual(len(lista["entradas"]), 5)
                self.assertTrue(all("perfil" in e for e in lista["entradas"]))
            else:   # pedir «todas» sin permiso no amplía nada
                self.assertEqual([e["texto"] for e in lista["entradas"]], [f"Entrada de {perfil} para probar"], perfil)
                self.assertFalse(any("perfil" in e or "nombre" in e for e in lista["entradas"]))

    def test_dos_personas_del_mismo_perfil_no_se_ven(self):
        self.dejar("gestor", "Ana", {**OK, "texto": "Entrada de Ana sobre el calendario"})
        self.dejar("gestor", "Bea", {**OK, "texto": "Entrada de Bea sobre el calendario"})
        lista = self.c.get("/mobile/buzon", headers=cab("gestor", "Bea")).get_json()["entradas"]
        self.assertEqual([e["texto"] for e in lista], ["Entrada de Bea sobre el calendario"])

    def test_la_respuesta_la_ve_quien_escribio(self):
        doc = self.dejar("limpieza").get_json()["id"]
        self.c.post("/mobile/buzon/estado", json={"id": doc, "estado": "hecho", "respuesta": "Arreglado, gracias"}, headers=cab("propietario", "Ione"))
        e = self.c.get("/mobile/buzon", headers=cab("limpieza")).get_json()["entradas"][0]
        self.assertEqual((e["estado"], e["respuesta"]), ("hecho", "Arreglado, gracias"))

    def test_perfil_y_nombre_los_pone_el_servidor(self):
        r = self.dejar("limpieza", None, {**OK, "perfil": "propietario", "nombre": "Ione", "estado": "hecho"}).get_json()
        d = self.db.a[r["id"]]
        self.assertEqual((d["perfil"], d["nombre"], d["estado"]), ("limpieza", "", "nuevo"))


class Validacion(Base):
    def test_tipo_texto_y_datos_sensibles(self):
        casos = [{**OK, "tipo": "otro"}, {**OK, "texto": "ab"}, {**OK, "texto": "x" * 1001},
                 {**OK, "texto": "El código de la puerta es 130773 y no abre"}, {**OK, "texto": "Escribe a juan.perez@gmail.com porque no llega"},
                 {**OK, "pantalla": "Llamar al 600123456"}]
        for datos in casos:
            r = self.dejar("gestor", "Ana", datos)
            self.assertEqual(r.status_code, 400, datos)
        self.assertEqual(self.db.a, {})

    def test_estado_no_valido_o_entrada_inexistente(self):
        doc = self.dejar("gestor", "Ana").get_json()["id"]
        h = cab("propietario", "Ione")
        self.assertEqual(self.c.post("/mobile/buzon/estado", json={"id": doc, "estado": "borrado"}, headers=h).status_code, 400)
        self.assertEqual(self.c.post("/mobile/buzon/estado", json={"id": "no-existe", "estado": "hecho"}, headers=h).status_code, 404)
        self.assertEqual(self.c.post("/mobile/buzon/estado", json={"id": doc}, headers=h).status_code, 400)


class Topes(Base):
    def test_tope_por_hora_y_es_por_persona(self):
        for _ in range(buzon.TOPE_HORA):
            self.assertEqual(self.dejar("gestor", "Ana").status_code, 200)
        self.assertEqual(self.dejar("gestor", "Ana").status_code, 429)
        self.assertEqual(self.dejar("gestor", "Bea").status_code, 200)   # otra persona no se ve afectada

    def test_tope_de_entradas_abiertas(self):
        with mock.patch.object(buzon, "TOPE_ABIERTAS", 2):
            self.assertEqual(self.dejar("gestor", "Ana").status_code, 200)
            self.assertEqual(self.dejar("gestor", "Bea").status_code, 200)
            self.assertEqual(self.dejar("limpieza").status_code, 429)
            doc = next(iter(self.db.a))
            self.c.post("/mobile/buzon/estado", json={"id": doc, "estado": "hecho"}, headers=cab("propietario", "Ione"))
            self.assertEqual(self.dejar("limpieza").status_code, 200)   # al cerrarse una, hay sitio

    def test_sin_firestore_no_rompe(self):
        with mock.patch.object(buzon.config, "db", None):
            self.assertEqual(self.dejar("gestor", "Ana").status_code, 503)
            self.assertEqual(self.c.get("/mobile/buzon", headers=cab("gestor", "Ana")).get_json()["entradas"], [])


class Aviso(unittest.TestCase):
    def test_el_aviso_lleva_tipo_y_perfil_pero_no_el_texto_ni_es_de_sistema(self):
        enviados = []

        class Hilo:
            def __init__(self, target, daemon=True): self.t = target
            def start(self): self.t()

        def falso(mensaje, tipo=None): enviados.append((mensaje, tipo))
        with mock.patch.object(buzon.threading, "Thread", Hilo), mock.patch("services.whatsapp.enviar_whatsapp_callmebot", falso):
            buzon._avisar(accesos.PERFILES["limpieza"], "fallo")
        self.assertEqual(len(enviados), 1)
        mensaje, tipo = enviados[0]
        self.assertIsNone(tipo)                         # aviso de negocio, no de sistema
        self.assertIn("Fallo", mensaje)
        self.assertIn("Limpieza", mensaje)

    def test_el_alta_avisa_con_el_tipo_y_sin_texto(self):
        db = Db()
        llamadas = []
        with mock.patch.object(buzon.config, "db", db), mock.patch.object(buzon, "_avisar", lambda p, t: llamadas.append((p.id, t))):
            buzon._envios.clear()
            buzon.crear(accesos.PERFILES["gestor"], "Ana", OK)
        self.assertEqual(llamadas, [("gestor", "fallo")])


if __name__ == "__main__":
    unittest.main()
