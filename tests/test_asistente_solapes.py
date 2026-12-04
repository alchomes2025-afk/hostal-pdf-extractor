"""Herramienta `solapes` del asistente: solo lectura, sin datos de contacto, y sin la Casa de la Primavera si el perfil no la ve."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mobile_asistente as asist
from services import solapes


def reserva(id_, room, llega, sale, nombre="Ana Pérez"):
    return {"id": id_, "roomId": room, "arrival": llega, "departure": sale, "apiReference": f"R{id_}", "firstName": nombre, "lastName": "",
            "email": "secreto@example.com", "phone": "+34600000000", "status": "confirmed"}


class Solapes(unittest.TestCase):
    def ejecutar(self, reservas, primavera=True):
        with mock.patch.object(solapes, "_leer_reservas", return_value=reservas), \
                mock.patch.object(asist, "hoy_madrid", return_value=__import__("datetime").date(2026, 12, 1)):
            return asist.ejecutar_herramienta("solapes", {}, {"primavera": primavera})

    def test_detecta_el_solape_y_no_filtra_contacto(self):
        r = self.ejecutar([reserva(1, 702395, "2026-12-03", "2026-12-06"), reserva(2, 702395, "2026-12-05", "2026-12-08")])
        self.assertEqual(r["total"], 1)
        texto = str(r)
        self.assertNotIn("secreto@example.com", texto)
        self.assertNotIn("+34600000000", texto)

    def test_salir_el_dia_que_entra_otra_no_es_solape(self):
        r = self.ejecutar([reserva(1, 702395, "2026-12-03", "2026-12-06"), reserva(2, 702395, "2026-12-06", "2026-12-08")])
        self.assertEqual(r["total"], 0)

    def test_sin_acceso_a_la_primavera_no_ve_sus_solapes(self):
        casa = [reserva(3, 720841, "2026-12-03", "2026-12-06"), reserva(4, 720841, "2026-12-05", "2026-12-08")]
        self.assertEqual(self.ejecutar(casa, primavera=False)["total"], 0)
        self.assertEqual(self.ejecutar(casa, primavera=True)["total"], 1)

    def test_la_herramienta_la_ven_los_perfiles_del_asistente(self):
        nombres = [t["function"]["name"] for t in asist.herramientas_para({"es_admin": False, "finanzas": False})]
        self.assertIn("solapes", nombres)


if __name__ == "__main__":
    unittest.main()
