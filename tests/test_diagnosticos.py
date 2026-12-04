import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mobile_routes
import routes.watchdog as wd
from services import diagnosticos as dg


def respuesta(datos, ok=True, codigo=200):
    r = mock.Mock()
    r.ok, r.status_code, r.text = ok, codigo, "x"
    r.json.return_value = datos
    r.raise_for_status.return_value = None
    return r


class Variables(unittest.TestCase):
    def test_solo_dice_si_estan_puestas_y_nunca_el_valor(self):
        with mock.patch.dict(os.environ, {"PIN_PORTAL": "12345", "WIFI_CLAVE_HOSTAL": "SecretoWifi", "PIN_LIMPIEZA": ""}):
            r = dg.variables_puestas()
        self.assertTrue(r["puestas"]["PIN_PORTAL"])
        self.assertTrue(r["puestas"]["WIFI_CLAVE_HOSTAL"])
        self.assertFalse(r["puestas"]["PIN_LIMPIEZA"])
        self.assertEqual(r["formato"]["PIN_PORTAL"], {"longitud": 5, "solo_cifras": True})
        self.assertNotIn("WIFI_CLAVE_HOSTAL", r["formato"])     # el wifi no entra en el formato
        self.assertNotIn("12345", repr(r))
        self.assertNotIn("SecretoWifi", repr(r))


class Calendario(unittest.TestCase):
    def test_rangos_compactos_y_crudo(self):
        datos = {"data": [{"calendar": [{"from": "2026-12-01", "to": "2026-12-05", "numAvail": 0, "price1": 80, "otro": 1}]}]}
        with mock.patch.object(mobile_routes, "b24_get", return_value=respuesta(datos)) as get, \
                mock.patch.object(mobile_routes, "get_access_token", return_value="t"):
            r = dg.calendario_habitacion("720841", "2026-12-01", "2026-12-31", incluir=["includeMinStay", "otra"])
            crudo = dg.calendario_habitacion("720841", "2026-12-01", "2026-12-31", crudo=True)
        self.assertEqual(r["rangos"], [{"desde": "2026-12-01", "hasta": "2026-12-05", "numAvail": 0, "price1": 80}])
        self.assertIn("otro", crudo["rangos"][0])
        params = get.call_args_list[0].kwargs["params"]
        self.assertEqual(params["includeMinStay"], "true")
        self.assertNotIn("otra", params)

    def test_error_de_beds24_lanza_con_el_motivo(self):
        with mock.patch.object(mobile_routes, "b24_get", return_value=respuesta({}, ok=False, codigo=403)), \
                mock.patch.object(mobile_routes, "get_access_token", return_value="t"):
            with self.assertRaisesRegex(RuntimeError, "Beds24 403"):
                dg.calendario_habitacion("720841")


class Mensajes(unittest.TestCase):
    def test_devuelve_lo_que_da_beds24(self):
        with mock.patch.object(dg, "get_beds24_access_token", return_value="t"), \
                mock.patch.object(dg.requests, "get", return_value=respuesta({"data": [{"message": "hola"}]})) as get:
            self.assertEqual(dg.historial_mensajes("123"), {"data": [{"message": "hola"}]})
        self.assertEqual(get.call_args.kwargs["params"], {"bookingId": "123"})


class Salud(unittest.TestCase):
    def test_estado_salud_no_envia_avisos_ni_escribe_estado(self):
        problemas = [("warning", "algo lento", "esperar")]
        with mock.patch.object(wd, "evaluar_salud", return_value=({"beds24": {"ok": True}}, problemas)), \
                mock.patch.object(wd, "alerta") as alerta, mock.patch.object(wd, "_watchdog_debe_avisar") as debe:
            r = dg.estado_salud()
        alerta.assert_not_called()
        debe.assert_not_called()
        self.assertTrue(r["ok"])          # un aviso (warning) no es crítico
        self.assertEqual(r["problemas"], [{"nivel": "warning", "descripcion": "algo lento", "accion": "esperar"}])

    def test_un_problema_critico_marca_no_ok(self):
        with mock.patch.object(wd, "evaluar_salud", return_value=({}, [("critico", "Beds24 caído", "revisar")])):
            self.assertFalse(dg.estado_salud()["ok"])

    def test_evaluar_salud_no_toca_los_avisos_de_negocio(self):
        """Los pasos 9+ (resúmenes, avisos) siguen en /watchdog; evaluar_salud no debe llamarlos."""
        import inspect
        fuente = inspect.getsource(wd.evaluar_salud)
        for nombre in ("enviar_resumenes_programados", "avisar_", "alerta(", "_watchdog_debe_avisar"):
            self.assertNotIn(nombre, fuente)


if __name__ == "__main__":
    unittest.main()
