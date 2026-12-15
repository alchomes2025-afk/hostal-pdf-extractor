"""
services/token_admin.py — Token compartido de administración (/diag-*, /watchdog, /resumen, /historial, /rebotes, /diagnostico, enviar códigos).

Se acepta:
  · API_TOKEN            el actual.
  · API_TOKEN_ANTERIOR   (opcional) el anterior, durante el cambio de token: así Apps Script, el panel de Historial y los favoritos siguen valiendo
                         hasta que se actualicen. Se quita cuando en los logs ya no aparezca «anterior».
  · TEST_TOKEN           token de pruebas; SIN valor por defecto: si la variable no está en Render, no se acepta ningún token de prueba.
Llega por la cabecera `X-Admin-Token` (preferible: no queda en los logs de acceso) o, como hasta ahora, por la query string / el cuerpo.
En los logs se anota CUÁL se usó (actual / anterior / prueba) y por dónde llegó, nunca el valor.
"""
import hmac
import logging

from flask import request

import config

logger = logging.getLogger(__name__)

CABECERA = "X-Admin-Token"


def _candidatos():
    """[(nombre, valor)] de los tokens configurados (los vacíos no cuentan). Lee config en cada llamada."""
    return [(n, v) for n, v in (("actual", config.API_TOKEN), ("anterior", getattr(config, "API_TOKEN_ANTERIOR", "")), ("prueba", config.TEST_TOKEN)) if v]


def _iguales(a, b):
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


def autorizado(token_recibido=""):
    """True si el token de la cabecera X-Admin-Token, o el recibido por query/cuerpo (`token_recibido`), es uno de los válidos."""
    for origen, valor in (("cabecera", request.headers.get(CABECERA, "")), ("consulta", token_recibido)):
        valor = str(valor or "")
        if not valor:
            continue
        for nombre, esperado in _candidatos():
            if _iguales(valor, esperado):
                logger.info(f"[token-admin] usado: {nombre} (por {origen}) en {request.path}")
                return True
    return False
