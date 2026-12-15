"""Ayuda de uso del asistente: «qué puedes y qué no puedes» sale de las herramientas y permisos REALES del perfil, y la guía de la app es coherente con los permisos."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mobile_asistente as asist
from services import accesos
from services import operativa_kb as kb

ASISTENTE = ("propietario", "gestor", "gestor_primavera", "sustituto")


def ctx_de(pid):
    p = accesos.PERFILES[pid]
    return {"perfil": pid, "es_admin": p.tiene(accesos.FINANZAS_HOSTAL), "finanzas": p.tiene(accesos.FINANZAS_PRIMAVERA), "emergencia": p.tiene(accesos.EMERGENCIA),
            "sin_pin": p.tiene(accesos.EMERGENCIA_SIN_PIN), "ver_pin": p.tiene(accesos.EMERGENCIA_VER_PIN), "primavera": p.tiene(accesos.PRIMAVERA),
            "alcance_completo": p.tiene(accesos.ASISTENTE_COMPLETO), "operativa": p.tiene(accesos.OPERATIVA), "contacto": p.tiene(accesos.CONTACTO_HUESPED),
            "sistema": p.tiene(accesos.SISTEMA)}


def ayuda(pid):
    return asist.ejecutar_herramienta("ayuda_asistente", {}, ctx_de(pid))


class Capacidades(unittest.TestCase):
    def test_toda_herramienta_tiene_su_frase(self):
        for t in asist.TOOLS:
            self.assertIn(t["function"]["name"], asist.CAPACIDADES, t["function"]["name"])

    def test_la_ven_todos_los_perfiles_del_asistente(self):
        for pid in ASISTENTE:
            self.assertIn("ayuda_asistente", [t["function"]["name"] for t in asist.herramientas_para(ctx_de(pid))], pid)

    def test_lo_que_puede_coincide_con_sus_herramientas(self):
        for pid in ASISTENTE:
            esperado = [asist.CAPACIDADES[t["function"]["name"]] for t in asist.herramientas_para(ctx_de(pid))]
            self.assertEqual(ayuda(pid)["puede"], esperado, pid)

    def test_gestor_no_tiene_dinero_ni_primavera_ni_operativa_ni_emergencia_ni_sistema(self):
        r = ayuda("gestor")
        texto = " ".join(r["no_puede"])
        for trozo in ("datos económicos", "La Casa de la Primavera", "tareas y procedimientos", "correos de emergencia", "información técnica"):
            self.assertIn(trozo, texto)
        puede = " ".join(r["puede"])
        self.assertNotIn("informe financiero", puede)
        self.assertNotIn("BORRADOR del correo", puede)

    def test_sustituto_prepara_emergencias_pero_no_ve_finanzas(self):
        r = ayuda("sustituto")
        self.assertTrue(any("BORRADOR del correo" in x for x in r["puede"]))
        self.assertFalse(any("informe financiero" in x for x in r["puede"]))
        self.assertTrue(any("correo electrónico de un huésped" in x for x in r["no_puede"]))

    def test_propietario_tiene_casi_todo(self):
        r = ayuda("propietario")
        self.assertTrue(any("informe financiero" in x for x in r["puede"]))
        self.assertTrue(any("salud del sistema" in x for x in r["puede"]))
        self.assertFalse(any("Casa de la Primavera" in x for x in r["no_puede"]))

    def test_nunca_promete_lo_que_no_puede(self):
        for pid in ASISTENTE:
            r = ayuda(pid)
            self.assertTrue(any("Crear, cambiar ni cancelar reservas" in x for x in r["no_puede"]), pid)
            self.assertTrue(any("PIN, claves de wifi" in x for x in r["no_puede"]), pid)
            self.assertIsNone(kb.texto_sospechoso(json.dumps(r, ensure_ascii=False).replace("62", "")) , pid)


class GuiaCoherenteConPermisos(unittest.TestCase):
    SEMILLAS = {s["id"]: s for s in json.load(open(kb.RUTA_BORRADORES, encoding="utf-8"))}

    def perfiles_con(self, *permisos):
        return sorted(p for p in ASISTENTE if any(accesos.PERFILES[p].tiene(x) for x in permisos))

    def esperar(self, id_, permisos, y_asistente=True):
        self.assertEqual(sorted(self.SEMILLAS[id_]["perfiles"]), self.perfiles_con(*permisos), id_)

    def test_cada_guia_va_a_quien_tiene_el_permiso(self):
        self.esperar("guia-precios", [accesos.PRECIOS])
        self.esperar("guia-finanzas", [accesos.FINANZAS_PRIMAVERA, accesos.FINANZAS_HOSTAL])
        self.esperar("guia-facturas", [accesos.FACTURAS])
        self.esperar("guia-emergencia", [accesos.EMERGENCIA])
        self.assertEqual(sorted(self.SEMILLAS["guia-operativa"]["perfiles"]), sorted(set(self.perfiles_con(accesos.OPERATIVA)) | {"gestor", "gestor_primavera"}))   # la guía es de todos, cada uno en su ámbito
        self.assertEqual(sorted(self.SEMILLAS["sis-codigos-llegada"]["perfiles"]), sorted(ASISTENTE))   # cómo llegan los códigos: general
        self.esperar("sis-codigos-acceso", [accesos.EMERGENCIA])           # el procedimiento de emergencia: solo quien lo puede hacer
        self.assertEqual(sorted(self.SEMILLAS["guia-limpieza"]["perfiles"]), ["limpieza", "propietario"])
        self.esperar("guia-operativa-propietario", [accesos.ENTRENAMIENTO])
        self.esperar("guia-historial-cambios", [accesos.SISTEMA])
        self.esperar("guia-reservas-bloqueos", [accesos.RESERVAS])

    def test_las_guias_generales_son_para_todos(self):
        for id_ in ("guia-acceso-perfiles", "guia-calendario", "guia-asistente"):
            self.assertEqual(sorted(self.SEMILLAS[id_]["perfiles"]), sorted(ASISTENTE), id_)


if __name__ == "__main__":
    unittest.main()
