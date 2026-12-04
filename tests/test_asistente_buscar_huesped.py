"""buscar_huesped: correo (nunca teléfono) solo para propietario, 2486 y 9999; comprobado en el servidor, no por el prompt."""
import datetime
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mobile_asistente as asist
from services import accesos

HOY = datetime.date(2026, 12, 4)


def datos(propiedad_id, reservas, emails):
    return {"t": 0, "reservas": reservas, "canceladas": [], "emails": emails, "incompleto": False}


def fila(id_, nombre, entra, sale, hab="Hab 1"):
    return {"id": id_, "checkin": entra, "checkout": sale, "noches": 2, "room_id": "702395", "habitacion": hab, "tipo": "x", "canal": "Booking.com",
            "huesped": nombre, "pais": "España", "creada": None, "antelacion": None, "bruto": 100.0, "comision": 10.0}


class PerfilPorHerramienta(unittest.TestCase):
    def ctx_de(self, perfil_id):
        p = accesos.PERFILES[perfil_id]
        return {"es_admin": p.tiene(accesos.FINANZAS_HOSTAL), "finanzas": False, "contacto": p.tiene(accesos.CONTACTO_HUESPED),
                "primavera": p.tiene(accesos.PRIMAVERA), "emergencia": False, "operativa": p.tiene(accesos.OPERATIVA)}

    def test_tabla_de_perfiles(self):
        esperado = {"propietario": True, "gestor": True, "gestor_primavera": True, "sustituto": False, "limpieza": False}
        for pid, debe in esperado.items():
            nombres = [t["function"]["name"] for t in asist.herramientas_para(self.ctx_de(pid))]
            self.assertEqual("buscar_huesped" in nombres, debe, pid)

    def test_sin_permiso_ni_el_nombre_de_la_herramienta_ni_datos(self):
        ctx = self.ctx_de("sustituto")
        self.assertNotIn("buscar_huesped", [t["function"]["name"] for t in asist.herramientas_para(ctx)])
        r = asist.ejecutar_herramienta("buscar_huesped", {"huesped": "Ana"}, ctx)
        self.assertIn("error", r)
        self.assertNotIn("@", str(r))

    def test_sistema_pide_el_permiso_en_la_regla_8(self):
        with_c = asist._system(dict(self.ctx_de("gestor")))
        sin_c = asist._system(dict(self.ctx_de("sustituto")))
        self.assertIn("buscar_huesped", with_c)
        self.assertNotIn("buscar_huesped", sin_c)


class Datos(unittest.TestCase):
    def ejecutar(self, args, emails, ctx_extra=None, reservas=None):
        reservas = reservas if reservas is not None else [fila(1, "Ana Pérez", datetime.date(2026, 12, 3), datetime.date(2026, 12, 6)),
                                                          fila(2, "Luis Gil", datetime.date(2026, 12, 10), datetime.date(2026, 12, 12), "Hab 2"),
                                                          fila(3, "Vieja Pasada", datetime.date(2026, 11, 1), datetime.date(2026, 11, 3))]
        ctx = {"contacto": True, "primavera": True}
        ctx.update(ctx_extra or {})
        with mock.patch.object(asist, "hoy_madrid", return_value=HOY), \
                mock.patch.object(asist, "_datos", side_effect=lambda pid: datos(pid, reservas, emails)):
            return asist.ejecutar_herramienta("buscar_huesped", args, ctx)

    def test_da_el_correo_real_y_nunca_telefono(self):
        r = self.ejecutar({"huesped": "ana", "propiedad": "hostal"}, {1: "ana@example.com"})
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["huespedes"][0]["correo"], "ana@example.com")
        self.assertEqual(r["huespedes"][0]["estado"], "alojado ahora")
        self.assertNotIn("telefono", str(r).lower())
        self.assertNotIn("phone", str(r).lower())

    def test_correo_de_reenvio_de_plataforma_no_se_da(self):
        r = self.ejecutar({"huesped": "ana", "propiedad": "hostal"}, {1: "x123@guest.booking.com"})
        self.assertIsNone(r["huespedes"][0]["correo"])
        self.assertNotIn("guest.booking.com", str(r))

    def test_en_curso_y_pasadas(self):
        r = self.ejecutar({"en_curso": True, "propiedad": "hostal"}, {1: "ana@example.com", 2: "luis@example.com"})
        self.assertEqual([f["numero_reserva"] for f in r["huespedes"]], [1])      # Luis llega más adelante; la pasada no sale
        r = self.ejecutar({"huesped": "vieja", "propiedad": "hostal"}, {})
        self.assertEqual(r["total"], 0)

    def test_sin_acceso_a_la_primavera_no_consulta_esa_propiedad(self):
        r = self.ejecutar({"huesped": "ana", "propiedad": "primavera"}, {1: "ana@example.com"}, {"primavera": False})
        self.assertIn("error", r)

    def test_exige_nombre_o_en_curso(self):
        self.assertIn("error", self.ejecutar({}, {}))


if __name__ == "__main__":
    unittest.main()
