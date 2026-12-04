"""Herramientas historial_mensajes, calendario_beds24 y estado_sistema: permisos en el servidor, sin texto de mensajes y sin valores de variables."""
import datetime
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mobile_asistente as asist
from services import accesos, diagnosticos

HOY = datetime.date(2026, 12, 4)


def reserva(id_, room_id, hab):
    return {"id": id_, "checkin": HOY, "checkout": HOY + datetime.timedelta(days=2), "noches": 2, "room_id": room_id, "habitacion": hab, "tipo": "x",
            "canal": "Booking.com", "huesped": "Ana", "pais": "España", "creada": None, "antelacion": None, "bruto": 1.0, "comision": 0.0}


def datos_falsos(pid):
    mr = asist._mr()
    if pid == mr.PROPERTY_ID_CASA_PRIMAVERA:
        return {"t": 0, "reservas": [reserva(900, "720841", "La Casa")], "canceladas": [], "emails": {}, "incompleto": False}
    return {"t": 0, "reservas": [reserva(100, "702395", "Hab 5")], "canceladas": [], "emails": {}, "incompleto": False}


def ctx_de(perfil_id):
    p = accesos.PERFILES[perfil_id]
    return {"es_admin": p.tiene(accesos.FINANZAS_HOSTAL), "finanzas": False, "contacto": p.tiene(accesos.CONTACTO_HUESPED), "sistema": p.tiene(accesos.SISTEMA),
            "primavera": p.tiene(accesos.PRIMAVERA), "emergencia": False, "operativa": p.tiene(accesos.OPERATIVA)}


class Tabla(unittest.TestCase):
    def test_estado_sistema_solo_propietario_y_las_otras_para_todos_los_del_asistente(self):
        for pid in ("propietario", "gestor", "gestor_primavera", "sustituto"):
            nombres = [t["function"]["name"] for t in asist.herramientas_para(ctx_de(pid))]
            self.assertEqual("estado_sistema" in nombres, pid == "propietario", pid)
            for comun in ("historial_mensajes", "calendario_beds24", "solapes"):
                self.assertIn(comun, nombres, f"{pid} {comun}")

    def test_sin_permiso_estado_sistema_no_devuelve_nada(self):
        with mock.patch.object(diagnosticos, "estado_salud", side_effect=AssertionError("no debe llamarse")):
            r = asist.ejecutar_herramienta("estado_sistema", {}, ctx_de("gestor"))
        self.assertIn("error", r)


class Mensajes(unittest.TestCase):
    def ejecutar(self, args, mensajes, ctx):
        with mock.patch.object(asist, "_datos", side_effect=datos_falsos), mock.patch.object(diagnosticos, "historial_mensajes", return_value=mensajes):
            return asist.ejecutar_herramienta("historial_mensajes", args, ctx)

    def test_resume_sin_pasar_el_texto(self):
        msgs = {"data": [{"time": "2026-12-03T10:00:00Z", "source": "host", "message": "Hola Ana, tu enlace https://alc-homes-checkin.web.app/?t=SECRETO123 y mi tel +34600111222"},
                         {"time": "2026-12-03T11:00:00Z", "source": "guest", "message": "gracias"}]}
        r = self.ejecutar({"reserva": "100"}, msgs, ctx_de("gestor"))
        self.assertEqual((r["total_mensajes"], r["con_enlace_de_checkin"]), (2, 1))
        texto = str(r)
        for filtrado in ("SECRETO123", "+34600111222", "Hola Ana", "gracias"):
            self.assertNotIn(filtrado, texto)

    def test_reserva_de_la_primavera_sin_acceso(self):
        r = self.ejecutar({"reserva": "900"}, {"data": []}, ctx_de("gestor"))
        self.assertIn("error", r)
        r = self.ejecutar({"reserva": "900"}, {"data": []}, ctx_de("gestor_primavera"))
        self.assertEqual(r["total_mensajes"], 0)

    def test_beds24_falla(self):
        with mock.patch.object(asist, "_datos", side_effect=datos_falsos), mock.patch.object(diagnosticos, "historial_mensajes", side_effect=Exception("boom token=ABC")):
            r = asist.ejecutar_herramienta("historial_mensajes", {"reserva": "100"}, ctx_de("gestor"))
        self.assertIn("error", r)
        self.assertNotIn("ABC", str(r))


class Calendario(unittest.TestCase):
    def test_una_habitacion_concreta_y_sin_primavera_para_quien_no_la_ve(self):
        falso = {"habitacion": "702395", "consultado": "x", "rangos": [{"desde": "2026-12-04", "hasta": "2026-12-05", "numAvail": 0, "price1": 50}]}
        with mock.patch.object(asist, "hoy_madrid", return_value=HOY), mock.patch.object(diagnosticos, "calendario_habitacion", return_value=falso) as cal:
            r = asist.ejecutar_herramienta("calendario_beds24", {"habitacion": "702395"}, ctx_de("gestor"))
            self.assertEqual(r["total_rangos"], 1)
            cal.assert_called_once()
            cal.reset_mock()
            r = asist.ejecutar_herramienta("calendario_beds24", {"habitacion": "720841"}, ctx_de("gestor"))
            self.assertIn("error", r)
            cal.assert_not_called()
            r = asist.ejecutar_herramienta("calendario_beds24", {"habitacion": "720841"}, ctx_de("gestor_primavera"))
            self.assertEqual(r["total_rangos"], 1)

    def test_rango_maximo(self):
        with mock.patch.object(asist, "hoy_madrid", return_value=HOY):
            r = asist.ejecutar_herramienta("calendario_beds24", {"habitacion": "702395", "desde": "2026-12-01", "hasta": "2027-06-01"}, ctx_de("propietario"))
        self.assertIn("error", r)


class Estado(unittest.TestCase):
    def test_sin_valores_de_variables(self):
        salud = {"ok": False, "problemas": [{"nivel": "critico", "descripcion": "Beds24 caído", "accion": "Revisar"}], "resultados": {"x": "TOKEN-SECRETO"}}
        with mock.patch.dict(os.environ, {"PIN_PORTAL": "654321"}), mock.patch.object(diagnosticos, "estado_salud", return_value=salud):
            r = asist.ejecutar_herramienta("estado_sistema", {}, ctx_de("propietario"))
        self.assertFalse(r["ok"])
        self.assertIn("PIN_PORTAL", r["variables_de_render"]["puestas"])
        texto = str(r)
        self.assertNotIn("654321", texto)
        self.assertNotIn("TOKEN-SECRETO", texto)


if __name__ == "__main__":
    unittest.main()
