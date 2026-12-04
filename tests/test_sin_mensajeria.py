import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import sin_mensajeria_avisos as sm
from services.sin_mensajeria_avisos import _sin_mensajeria, texto_aviso

EXPEDIA_EAN = {
    "referer": "Expedia Affiliate Network", "canal": "Expedia", "book_id": 94390525, "api_reference": "2577279377",
    "nombre_huesped": {"nombre": "María de los Ángeles", "apellidos": "Gómez Manzanero"},
    "telefono": "11  111111111", "movil": "", "email": "brhsadq1q6@m.expediapartnercentral.com",
    "nombre_habitacion": "Deluxe", "arrival": "2026-10-17", "departure": "2026-10-18", "country": "ES",
}

# Reserva real de Expedia «normal» (la de Mustafa Sevim, 2026-12-03): sin mensaje automático con el enlace.
EXPEDIA_NORMAL = {
    "referer": "Expedia", "canal": "Expedia", "book_id": 96145151, "api_reference": "2602016213",
    "nombre_huesped": {"nombre": "MUSTAFA", "apellidos": "SEVIM"}, "telefono": "90 506 8293414", "movil": "",
    "email": "9mp9hittbq@m.expediapartnercentral.com", "nombre_habitacion": "Playa Lanuza",
    "arrival": "2026-12-03", "departure": "2026-12-04", "country": "",
}

BOOKING = {"referer": "Booking.com", "canal": "Booking.com", "book_id": 96944163, "arrival": "2026-12-01", "departure": "2026-12-02"}


class SinMensajeria(unittest.TestCase):
    def test_afiliados_de_expedia_se_detecta(self):
        self.assertIn("no admite mensajes", _sin_mensajeria(EXPEDIA_EAN))

    def test_cualquier_reserva_de_expedia_avisa_aunque_no_sea_de_afiliados(self):
        self.assertIn("Expedia", _sin_mensajeria(EXPEDIA_NORMAL))
        self.assertNotIn("no admite mensajes", _sin_mensajeria(EXPEDIA_NORMAL))
        self.assertIsNotNone(_sin_mensajeria({"referer": "Expedia"}))
        self.assertIsNotNone(_sin_mensajeria({"canal": "expedia", "referer": ""}))

    def test_el_resto_de_canales_no(self):
        for e in (BOOKING, {"canal": "Hostelworld", "referer": "Hostelworld.com"}, {"canal": "Trip", "referer": ""},
                  {"canal": "Airbnb", "referer": ""}, {"canal": "Directo", "referer": ""}, {"referer": ""}, {"referer": None}):
            self.assertIsNone(_sin_mensajeria(e), e)

    def test_texto_lleva_todos_los_datos(self):
        t = texto_aviso(EXPEDIA_EAN, _sin_mensajeria(EXPEDIA_EAN))
        for dato in ("María de los Ángeles Gómez Manzanero", "Expedia (Expedia Affiliate Network)", "2577279377",
                     "94390525", "brhsadq1q6@m.expediapartnercentral.com", "2026-10-17"):
            self.assertIn(dato, t)
        self.assertIn("ficticio", t)   # el teléfono 11 111111111 no se presenta como real

    def test_el_aviso_de_una_reserva_normal_lleva_el_telefono_real_y_dice_que_se_envie_a_mano(self):
        with mock.patch.object(sm, "url_checkin", return_value="https://alc-homes-checkin.web.app/?t=XYZ&l=en"):
            t = texto_aviso(EXPEDIA_NORMAL, _sin_mensajeria(EXPEDIA_NORMAL))
        for dato in ("MUSTAFA SEVIM", "Expedia", "2602016213", "90 506 8293414", "Playa Lanuza", "2026-12-03", "a mano"):
            self.assertIn(dato, t)
        self.assertNotIn("ficticio", t)
        self.assertIn("Enlace personal de check-in para mandarle:\nhttps://alc-homes-checkin.web.app/?t=XYZ&l=en", t)

    def test_el_enlace_va_en_el_idioma_del_huesped(self):
        llamadas = []
        with mock.patch.object(sm, "url_checkin", side_effect=lambda b, i: llamadas.append(i) or "u"):
            sm._enlace_checkin({"book_id": 1, "country": "ES"})
            sm._enlace_checkin({"book_id": 2, "country": "TR"})
            sm._enlace_checkin({"book_id": 3, "country": ""})
        self.assertEqual(llamadas, ["es", "en", "en"])

    def test_si_falla_el_enlace_el_aviso_sale_igual(self):
        with mock.patch.object(sm, "url_checkin", side_effect=RuntimeError("sin clave")):
            t = texto_aviso(EXPEDIA_NORMAL, _sin_mensajeria(EXPEDIA_NORMAL))
        self.assertIn("MUSTAFA SEVIM", t)
        self.assertNotIn("Enlace personal", t)


class AvisoDelWatchdog(unittest.TestCase):
    def setUp(self):
        self.alerta = mock.Mock()
        self.avisados = set()
        self.entradas = [EXPEDIA_NORMAL, EXPEDIA_EAN, BOOKING]

        def marcar(avisados, book_id):
            self.avisados.add(str(book_id))

        for obj, nombre, valor in ((sm, "alerta", self.alerta),
                                   (sm, "obtener_bookings_rango_beds24", mock.Mock(side_effect=lambda *a, **k: list(self.entradas))),
                                   (sm, "_leer_avisados", mock.Mock(side_effect=lambda: set(self.avisados))),
                                   (sm, "_marcar_avisado", marcar),
                                   (sm, "url_checkin", mock.Mock(return_value="https://x/?t=1"))):
            p = mock.patch.object(obj, nombre, valor)
            p.start()
            self.addCleanup(p.stop)

    def test_avisa_de_cada_reserva_de_expedia_una_sola_vez_y_no_de_booking(self):
        sm.avisar_reservas_sin_mensajeria()
        self.assertEqual(self.alerta.call_count, 2)
        textos = " ".join(c.args[1] for c in self.alerta.call_args_list)
        self.assertIn("MUSTAFA SEVIM", textos)
        self.assertIn("Gómez Manzanero", textos)
        self.assertNotIn("96944163", textos)
        sm.avisar_reservas_sin_mensajeria()
        self.assertEqual(self.alerta.call_count, 2)       # la segunda pasada no repite

    def test_una_reserva_nueva_de_expedia_avisa_en_la_siguiente_pasada(self):
        sm.avisar_reservas_sin_mensajeria()
        self.entradas.append({**EXPEDIA_NORMAL, "book_id": 97000000, "nombre_huesped": {"nombre": "Ana", "apellidos": "Ruiz"}})
        sm.avisar_reservas_sin_mensajeria()
        self.assertEqual(self.alerta.call_count, 3)
        self.assertIn("Ana Ruiz", self.alerta.call_args.args[1])

    def test_el_aviso_es_de_reservas_no_de_sistema(self):
        """Sin tipo: no llega al número 2 de CallMeBot ni al chat «solo sistema» de Telegram."""
        sm.avisar_reservas_sin_mensajeria()
        for c in self.alerta.call_args_list:
            self.assertNotIn("tipo", c.kwargs)
            self.assertEqual(c.kwargs.get("nivel"), "warning")


if __name__ == "__main__":
    unittest.main()
