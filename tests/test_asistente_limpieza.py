"""Asistente acotado de la limpiadora (4268) y respuesta «no recogido» idéntica para quien no tiene acceso."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mobile_asistente as asist
from services import accesos
from services import operativa_kb as kb

SEMILLAS = json.load(open(kb.RUTA_BORRADORES, encoding="utf-8"))
CTX = {"perfil": "limpieza", "limpieza": True, "operativa": False, "alcance_completo": False, "primavera": True}
RESERVAS = [{"roomId": "720841", "status": "confirmed", "arrival": "2099-01-10", "departure": "2099-01-13", "guestName": "Maria Garcia", "email": "maria@example.com", "price": 480, "phone": "+34600111222"},
            {"roomId": "720841", "status": "cancelled", "arrival": "2099-01-20", "departure": "2099-01-22", "guestName": "Cancelado Cancelado"},
            {"roomId": "111", "status": "confirmed", "arrival": "2099-01-11", "departure": "2099-01-12", "guestName": "Otro Hostal"}]


def aprobadas():
    return [{**s, "id": s["id"], "tipo": kb.TIPO_SISTEMA, "estado": "aprobado", "propiedad": ""} for s in SEMILLAS]


class Limpieza(unittest.TestCase):
    def test_solo_tiene_tres_herramientas(self):
        self.assertEqual(sorted(t["function"]["name"] for t in asist.herramientas_para(CTX)), sorted(asist.HERRAMIENTAS_LIMPIEZA))

    def test_cualquier_otra_herramienta_se_rechaza_aunque_el_modelo_la_invente(self):
        for nombre in asist.HERRAMIENTAS:
            if nombre in asist.HERRAMIENTAS_LIMPIEZA:
                continue
            r = asist.ejecutar_herramienta(nombre, "{}", CTX)
            self.assertIn("error", r, nombre)
            self.assertIn("no está disponible", r["error"], nombre)

    def test_el_calendario_no_lleva_nombres_ni_contacto_ni_precios_ni_otras_propiedades(self):
        import mobile_limpieza
        from services import incidencias_limpieza as inc
        with mock.patch.object(mobile_limpieza, "_reservas", return_value=RESERVAS), mock.patch.object(inc, "dias", return_value=["2099-01-15"]), \
                mock.patch.object(asist, "hoy_madrid", return_value=__import__("datetime").date(2099, 1, 1)):
            r = asist.ejecutar_herramienta("calendario_limpieza", "{}", CTX)
        texto = json.dumps(r, ensure_ascii=False)
        for secreto in ("Maria", "Garcia", "example.com", "480", "600111222", "Cancelado", "Otro Hostal"):
            self.assertNotIn(secreto, texto)
        self.assertEqual(r["noches_ocupadas"], ["2099-01-10", "2099-01-11", "2099-01-12"])
        self.assertEqual((r["llegadas"], r["salidas"], r["dias_con_incidencia"]), (["2099-01-10"], ["2099-01-13"], ["2099-01-15"]))

    def test_el_prompt_no_lleva_finanzas_operativa_ni_datos_de_huespedes(self):
        s = asist._system(CTX)
        self.assertIn("calendario_limpieza", s)
        for prohibido in ("finanzas_mes", "buscar_operativa", "preparar_correo_codigos", "buscar_huesped", "ingresos brutos"):
            self.assertNotIn(prohibido, s)

    def test_busca_en_el_sistema_solo_su_guia(self):
        with mock.patch.object(kb, "entradas", side_effect=lambda estado="aprobado", forzar=False, primavera=True: aprobadas()):
            r = asist.ejecutar_herramienta("buscar_sistema", {"consulta": "pantalla de limpieza incidencia"}, CTX)
            self.assertEqual([e["titulo"] for e in r["entradas"]], ["Tu pantalla de limpieza y cómo usar el asistente"])
            for consulta in ("arquitectura render firebase despliegue", "finanzas ingresos", "estados checkin pending_early webhook rpv"):
                r = asist.ejecutar_herramienta("buscar_sistema", {"consulta": consulta}, CTX)
                self.assertEqual(r["entradas"], [], consulta)

    def test_la_ayuda_dice_lo_que_no_puede(self):
        r = asist.ejecutar_herramienta("ayuda_asistente", "{}", CTX)
        texto = json.dumps(r, ensure_ascii=False)
        self.assertIn("Limpieza", r["perfil"])
        self.assertIn("huéspedes", texto)
        self.assertIsNone(kb.texto_sospechoso(texto.replace("365", "")))

    def test_permisos_del_perfil(self):
        p = accesos.PERFILES["limpieza"]
        self.assertTrue(p.tiene(accesos.ASISTENTE_LIMPIEZA))
        for no in (accesos.ASISTENTE, accesos.CALENDARIO, accesos.RESERVAS, accesos.OPERATIVA, accesos.CONTACTO_HUESPED, accesos.FINANZAS_HOSTAL, accesos.SISTEMA):
            self.assertFalse(p.tiene(no), no)
        for pid, otro in accesos.PERFILES.items():
            if pid != "limpieza":
                self.assertFalse(otro.tiene(accesos.ASISTENTE_LIMPIEZA), pid)


class NoRecogidoIdentico(unittest.TestCase):
    """Preguntar por algo que existe solo para otros perfiles da EXACTAMENTE lo mismo que preguntar por algo que no existe."""
    def test_gestor_y_sustituto_no_distinguen_lo_oculto_de_lo_inexistente(self):
        with mock.patch.object(kb, "entradas", side_effect=lambda estado="aprobado", forzar=False, primavera=True: aprobadas()):
            for perfil in ("gestor", "gestor_primavera", "sustituto", "limpieza"):
                ctx = {"perfil": perfil, "operativa": perfil == "sustituto", "limpieza": perfil == "limpieza"}
                oculto = asist.ejecutar_herramienta("buscar_sistema", {"consulta": "arquitectura render firebase despliegue variables"}, ctx)
                inexistente = asist.ejecutar_herramienta("buscar_sistema", {"consulta": "zzzz qqqq wwww xxxx"}, ctx)
                self.assertEqual(oculto, inexistente, perfil)


if __name__ == "__main__":
    unittest.main()
