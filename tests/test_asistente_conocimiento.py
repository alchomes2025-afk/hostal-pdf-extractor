"""Conocimiento del sistema para el asistente: filtrado por perfil EN EL SERVIDOR, sin secretos, sin pisar lo existente y sin salir por la operativa."""
import json
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mobile_asistente as asist
from services import accesos
from services import operativa_kb as kb

SEMILLAS = json.load(open(kb.RUTA_BORRADORES, encoding="utf-8"))
TECNICAS = {"sis-arquitectura", "sis-despliegue", "sis-variables-render", "sis-privacidad-asistentes", "sis-avisos", "sis-webhook-rpv"}


def aprobadas():
    return [{**s, "id": s["id"], "tipo": kb.TIPO_SISTEMA, "estado": "aprobado", "propiedad": ""} for s in SEMILLAS]


class Semillas(unittest.TestCase):
    def test_todas_validan_y_no_llevan_secretos(self):
        for s in SEMILLAS:
            limpio = kb.validar({**s, "tipo": kb.TIPO_SISTEMA, "estado": "borrador"})
            self.assertEqual(limpio["estado"], "borrador")
            self.assertIsNone(kb.texto_sospechoso(f"{s['titulo']}\n{s['contenido']}"), s["id"])

    def test_no_aparece_ningun_pin_ni_codigo_conocido(self):
        pines = [str(p) for p in ("1379", "2486", "9999", "2589", "4268", "1432")]
        todo = json.dumps(SEMILLAS, ensure_ascii=False)
        for p in pines:
            self.assertNotIn(p, todo)
        for numero in re.findall(r"(?<![\w.:/-])\d{4,6}(?![\w.:/-])", todo):
            self.fail(f"número sospechoso en las semillas: {numero}")

    def test_lo_tecnico_es_solo_del_propietario(self):
        for s in SEMILLAS:
            if s["id"] in TECNICAS:
                self.assertEqual(s["perfiles"], ["propietario"], s["id"])

    def test_los_perfiles_existen_y_ids_validos(self):
        for s in SEMILLAS:
            self.assertTrue(set(s["perfiles"]) <= set(accesos.PERFILES), s["id"])
            self.assertTrue(re.fullmatch(r"[A-Za-z0-9_-]{4,40}", s["id"]), s["id"])

    def test_se_rechaza_un_secreto_pegado_a_mano(self):
        base = {"tipo": kb.TIPO_SISTEMA, "titulo": "Prueba", "perfiles": ["propietario"]}
        for malo in ("el pin es 123456", "token whsec_abcdef", "escribe a alguien@example.com", "llama al +34600111222",
                     "clave AbCdEfGhIjKlMnOpQrStUvWxYz012345"):
            with self.assertRaises(kb.ErrorKB, msg=malo):
                kb.validar({**base, "contenido": malo})
        with mock.patch.dict(os.environ, {"WIFI_CLAVE_HOSTAL": "claveSecretaX"}):
            with self.assertRaises(kb.ErrorKB):
                kb.validar({**base, "contenido": "la clave es clavesecretax"})

    def test_sin_perfiles_no_se_guarda(self):
        with self.assertRaises(kb.ErrorKB):
            kb.validar({"tipo": kb.TIPO_SISTEMA, "titulo": "Prueba", "contenido": "texto limpio", "perfiles": []})


class FiltradoPorPerfil(unittest.TestCase):
    def buscar(self, perfil, consulta):
        with mock.patch.object(kb, "entradas", side_effect=lambda estado="aprobado", forzar=False, primavera=True: aprobadas()):
            return kb.buscar_sistema(consulta, perfil)

    def titulos(self, perfil, consulta):
        return {e["titulo"] for e in self.buscar(perfil, consulta)}

    def test_lo_tecnico_solo_lo_ve_el_propietario(self):
        tecnicos = {s["titulo"] for s in SEMILLAS if s["id"] in TECNICAS}
        for consulta in ("arquitectura del sistema render firebase", "despliegue ramas fusionar", "privacidad groq rgpd", "avisos callmebot telegram",
                         "variables render wifi", "webhook rpv svix"):
            self.assertTrue(self.titulos("propietario", consulta) & tecnicos, consulta)
            for perfil in ("gestor", "gestor_primavera", "sustituto", "limpieza"):
                self.assertFalse(self.titulos(perfil, consulta) & tecnicos, f"{perfil}: {consulta}")

    def test_lo_operativo_lo_ven_los_perfiles_del_asistente(self):
        for perfil in ("propietario", "gestor", "gestor_primavera", "sustituto"):
            self.assertTrue(self.buscar(perfil, "estados del check-in pre_checkin staying"), perfil)
            self.assertTrue(self.buscar(perfil, "reservas que se pisan sobreventa"), perfil)
        self.assertEqual(self.buscar("limpieza", "estados del check-in"), [])

    def test_los_codigos_de_emergencia_solo_propietario_y_sustituto(self):
        emergencia = {s["titulo"] for s in SEMILLAS if s["id"] == "sis-codigos-acceso"}
        self.assertTrue(self.titulos("sustituto", "correo de códigos emergencia borrador") & emergencia)
        self.assertTrue(self.titulos("propietario", "correo de códigos emergencia borrador") & emergencia)
        for perfil in ("gestor", "gestor_primavera"):
            self.assertFalse(self.titulos(perfil, "correo de códigos emergencia borrador") & emergencia, perfil)

    def test_sin_perfil_no_devuelve_nada(self):
        self.assertEqual(self.buscar("", "estados del check-in"), [])

    def test_la_herramienta_usa_el_perfil_del_contexto_no_el_que_pida_el_modelo(self):
        with mock.patch.object(kb, "entradas", side_effect=lambda estado="aprobado", forzar=False, primavera=True: aprobadas()):
            r = asist.ejecutar_herramienta("buscar_sistema", {"consulta": "arquitectura render firebase", "perfil": "propietario"}, {"perfil": "gestor"})
        self.assertFalse({e["titulo"] for e in r["entradas"]} & {s["titulo"] for s in SEMILLAS if s["id"] in TECNICAS})

    def test_buscar_operativa_nunca_devuelve_entradas_del_sistema(self):
        with mock.patch.object(kb, "entradas", side_effect=lambda estado="aprobado", forzar=False, primavera=True: aprobadas()):
            self.assertEqual(kb.buscar("arquitectura render firebase despliegue"), [])
            self.assertEqual(kb.temas(), [])

    def test_buscar_operativa_cae_al_sistema_si_no_hay_nada(self):
        """Fallo real: «huésped no ha recibido el enlace» existe en el sistema y la operativa decía «no recogido»."""
        with mock.patch.object(kb, "entradas", side_effect=lambda estado="aprobado", forzar=False, primavera=True: aprobadas()):
            r = asist.ejecutar_herramienta("buscar_operativa", {"consulta": "un huésped no ha recibido el enlace de check-in"}, {"perfil": "propietario"})
            self.assertTrue(r["entradas"])
            self.assertTrue(any("enlace" in e["titulo"].lower() for e in r["entradas"]))
            # el perfil sigue mandando: un perfil sin esa entrada no la recibe por esta vía
            r2 = asist.ejecutar_herramienta("buscar_operativa", {"consulta": "arquitectura render firebase despliegue"}, {"perfil": "gestor"})
            self.assertFalse({e["titulo"] for e in r2["entradas"]} & {s["titulo"] for s in SEMILLAS if s["id"] in TECNICAS})
            # sin perfil no se consulta el sistema
            r3 = asist.ejecutar_herramienta("buscar_operativa", {"consulta": "un huésped no ha recibido el enlace de check-in"}, {})
            self.assertEqual(r3["entradas"], [])

    def test_solo_aprobadas(self):
        borradores = [{**e, "estado": "borrador"} for e in aprobadas()]
        with mock.patch.object(kb, "entradas", side_effect=lambda estado="aprobado", forzar=False, primavera=True: [e for e in borradores if estado is None or e["estado"] == estado]):
            self.assertEqual(kb.buscar_sistema("estados del check-in", "propietario"), [])


class Importar(unittest.TestCase):
    def test_no_pisa_lo_que_ya_existe(self):
        docs = {}

        class Col:
            def document(self, i):
                return mock.Mock(set=lambda d, _i=i: docs.__setitem__(_i, d))

        db = mock.Mock(collection=lambda n: Col())
        existente = {"id": SEMILLAS[0]["id"], "estado": "aprobado", "tipo": kb.TIPO_SISTEMA}
        with mock.patch.object(kb.config, "db", db), mock.patch.object(kb, "entradas", return_value=[existente]):
            r = kb.importar_borradores("Ana")
        self.assertEqual((r["creadas"], r["existentes"]), (len(SEMILLAS) - 1, 1))
        self.assertNotIn(SEMILLAS[0]["id"], docs)
        self.assertTrue(all(d["estado"] == "borrador" for d in docs.values()))

    def test_el_editor_conserva_los_perfiles_al_editar(self):
        guardado = {}

        class Col:
            def document(self, i):
                return mock.Mock(set=lambda d: guardado.update(d))

        previa = {"id": "sis-perfiles", "tipo": kb.TIPO_SISTEMA, "perfiles": ["propietario"], "estado": "borrador"}
        with mock.patch.object(kb.config, "db", mock.Mock(collection=lambda n: Col())), mock.patch.object(kb, "una", return_value=previa):
            kb.guardar({"id": "sis-perfiles", "tipo": kb.TIPO_SISTEMA, "titulo": "Perfiles", "contenido": "texto limpio", "estado": "aprobado"}, "Ione")
        self.assertEqual(guardado["perfiles"], ["propietario"])
        self.assertEqual(guardado["estado"], "aprobado")


class GuardaNoRecogido(unittest.TestCase):
    """El MODELO contesta «no recogido» sin llamar a ninguna herramienta: el servidor busca y repite la ronda (una vez)."""

    class Resp:
        status_code = 200
        def __init__(self, mensaje): self.m = mensaje
        def json(self): return {"choices": [{"message": self.m}]}

    def correr(self, ctx, pregunta, guion):
        """guion: función(messages) → mensaje del modelo. Devuelve (respuesta, lista de listas de mensajes vistos por el modelo)."""
        vistos = []

        def falso(messages, deadline, con_herramientas, ctx=None):
            vistos.append([dict(m) for m in messages])
            return self.Resp(guion(messages, len(vistos)))
        with mock.patch.object(kb, "entradas", side_effect=lambda estado="aprobado", forzar=False, primavera=True: aprobadas()), mock.patch.object(asist, "_llamar_groq", falso):
            r, status = asist.responder([{"role": "user", "content": pregunta}], ctx)
        return r, vistos

    NO_RECOGIDO = {"content": "Eso todavía no está recogido: consúltalo con Ione."}
    PREGUNTA = "¿qué puedo hacer si un huésped no ha recibido el enlace de check-in?"

    def test_sin_herramienta_busca_el_servidor_y_la_respuesta_trae_la_entrada(self):
        def guion(messages, n):
            if n == 1:
                return self.NO_RECOGIDO
            herramienta = [m for m in messages if m.get("role") == "tool"][-1]["content"]
            titulo = json.loads(herramienta)["entradas"][0]["titulo"]
            return {"content": f"Según la guía: {titulo}"}
        r, vistos = self.correr({"perfil": "propietario", "operativa": True}, self.PREGUNTA, guion)
        self.assertTrue(r["ok"])
        self.assertIn("enlace de check-in", r["respuesta"])
        self.assertNotIn("todavía no está recogido", r["respuesta"])
        self.assertEqual(len(vistos), 2)

    def test_si_de_verdad_no_hay_nada_se_deja_la_respuesta_y_no_se_repite(self):
        r, vistos = self.correr({"perfil": "propietario", "operativa": True}, "¿cuál es la capital de Mongolia exactamente?", lambda m, n: self.NO_RECOGIDO)
        self.assertIn("todavía no está recogido", r["respuesta"])
        self.assertEqual(len(vistos), 1)

    def test_el_perfil_sigue_mandando_en_la_guarda(self):
        r, vistos = self.correr({"perfil": "gestor", "operativa": False}, "¿cómo es la arquitectura de render firebase y el despliegue?", lambda m, n: self.NO_RECOGIDO)
        self.assertIn("todavía no está recogido", r["respuesta"])   # lo técnico es solo del propietario: no se inyecta nada
        self.assertEqual(len(vistos), 1)

    def test_si_ya_busco_no_hay_guarda(self):
        def guion(messages, n):
            if n == 1:
                return {"content": "", "tool_calls": [{"id": "x", "type": "function", "function": {"name": "buscar_operativa", "arguments": json.dumps({"consulta": "algo muy raro zzzz"})}}]}
            return self.NO_RECOGIDO
        r, vistos = self.correr({"perfil": "propietario", "operativa": True}, "algo muy raro zzzz", guion)
        self.assertEqual(len(vistos), 2)   # buscó el modelo (sin resultado): no se repite por la guarda
        self.assertIn("todavía no está recogido", r["respuesta"])


    def _importar_con(self, previas):
        cambios = {}

        class Col:
            def document(self, i):
                return mock.Mock(set=lambda d: None, update=lambda d, _i=i: cambios.__setitem__(_i, d))

        db = mock.Mock(collection=lambda n: Col())
        with mock.patch.object(kb.config, "db", db), mock.patch.object(kb, "entradas", return_value=previas):
            r = kb.importar_borradores("Ana")
        return r, cambios

    def test_ajusta_perfiles_de_las_existentes_con_prudencia(self):
        por = {s["id"]: s for s in SEMILLAS}
        ampliable = por["guia-operativa"]            # semilla: propietario, gestor, gestor_primavera, sustituto
        restringible = por["sis-codigos-acceso"]     # semilla: propietario, sustituto
        editada = por["guia-calendario"]
        previas = [
            {"id": ampliable["id"], "tipo": kb.TIPO_SISTEMA, "estado": "aprobado", "contenido": ampliable["contenido"], "perfiles": ["propietario", "sustituto"]},
            {"id": restringible["id"], "tipo": kb.TIPO_SISTEMA, "estado": "aprobado", "contenido": "texto editado a mano", "perfiles": ["propietario", "gestor", "gestor_primavera", "sustituto"]},
            {"id": editada["id"], "tipo": kb.TIPO_SISTEMA, "estado": "aprobado", "contenido": "otro texto editado", "perfiles": ["propietario"]},
        ]
        r, cambios = self._importar_con(previas)
        self.assertEqual(cambios["guia-operativa"]["perfiles"], ampliable["perfiles"])               # ampliar: texto idéntico → se aplica
        self.assertEqual(cambios["sis-codigos-acceso"]["perfiles"], ["propietario", "sustituto"])    # restringir: siempre
        self.assertNotIn("guia-calendario", cambios)                                                 # ampliar con el texto editado: no se toca
        self.assertEqual(r["perfiles_pendientes"], ["guia-calendario"])
        self.assertEqual(sorted(r["perfiles_actualizados"]), ["guia-operativa", "sis-codigos-acceso"])
        for c in cambios.values():
            self.assertEqual(set(c), {"perfiles", "actualizado", "editado_por"})   # nunca el texto ni el estado


class Rutas(unittest.TestCase):
    def test_importar_solo_con_permiso_de_entrenamiento(self):
        import rutas_permisos
        self.assertEqual(rutas_permisos.PERMISOS_RUTAS["operativa.kb_importar_sistema"], (accesos.ENTRENAMIENTO,))


if __name__ == "__main__":
    unittest.main()
