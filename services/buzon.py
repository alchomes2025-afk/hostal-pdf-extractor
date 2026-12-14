"""
services/buzon.py — Buzón de sugerencias e incidencias de la App de Gestión.

Cualquier perfil deja una entrada (fallo, mejora o duda) y el propietario las gestiona: estado nuevo → en_curso → hecho / descartado, con una respuesta
que ve quien la escribió. Firestore, colección `buzon_app`, un documento por entrada:
  {ts, perfil, nombre, tipo, texto, pantalla, estado, respuesta, respondido_por, respondido_ts, actualizado}

El perfil y el nombre los pone el SERVIDOR (sesión firmada): el cliente no los manda. Cada perfil ve solo lo suyo (mismo perfil y mismo nombre); el propietario ve todo.
Sin datos de huéspedes ni códigos: se rechaza el texto que parezca llevar un secreto o un dato personal (el mismo filtro que la base de conocimiento).
Topes: por persona, por hora y por día; y un máximo de entradas abiertas en total, para que no se pueda llenar. Nada de aquí lanza excepción hacia arriba salvo ErrorBuzon.
"""
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone

import config
from services import operativa_kb

logger = logging.getLogger(__name__)

COLECCION = "buzon_app"
TIPOS = {"fallo": "🐞 Fallo", "mejora": "💡 Mejora", "duda": "❓ Duda"}
ESTADOS = ("nuevo", "en_curso", "hecho", "descartado")
ABIERTOS = ("nuevo", "en_curso")
MAX_TEXTO = 1000
MAX_PANTALLA = 80
MAX_RESPUESTA = 1000
TOPE_HORA = 5
TOPE_DIA = 15
TOPE_ABIERTAS = 300
TOPE_LISTA = 300
_TELEFONO = re.compile(r"(?:\d[\s.-]?){7,}")   # un teléfono sin prefijo (que el filtro general no ve)
_envios = {}   # clave de persona → instantes (time.time()) de sus últimas altas; un solo worker, se reinicia con el servicio (los topes de Firestore los cubre TOPE_ABIERTAS)


class ErrorBuzon(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def _col():
    return config.db.collection(COLECCION) if config.db is not None else None


def clave_persona(perfil_id, nombre):
    return f"{perfil_id}|{(nombre or '').strip().lower()}"


def _limpio(valor, maximo):
    return " ".join(str(valor or "").split())[:maximo] if maximo <= MAX_PANTALLA else "\n".join(l.rstrip() for l in str(valor or "").strip().splitlines())[:maximo]


def _sensible(campo):
    return operativa_kb.texto_sospechoso(campo) or ("lleva un teléfono" if _TELEFONO.search(campo) else None)


def _comprobar_topes(clave, ahora):
    recientes = [t for t in _envios.get(clave, []) if ahora - t < 86400]
    if len([t for t in recientes if ahora - t < 3600]) >= TOPE_HORA:
        raise ErrorBuzon("Has enviado muchas entradas seguidas. Espera un rato antes de dejar otra.", 429)
    if len(recientes) >= TOPE_DIA:
        raise ErrorBuzon("Has llegado al máximo de entradas de hoy. Mañana podrás dejar más.", 429)
    _envios[clave] = recientes


def validar(datos):
    tipo = str((datos or {}).get("tipo") or "").strip()
    if tipo not in TIPOS:
        raise ErrorBuzon("Elige el tipo: fallo, mejora o duda")
    texto = _limpio(datos.get("texto"), MAX_TEXTO)
    if len(texto) < 5:
        raise ErrorBuzon("Cuéntalo con un poco más de detalle (al menos unas palabras)")
    if len(str(datos.get("texto") or "").strip()) > MAX_TEXTO:
        raise ErrorBuzon(f"Máximo {MAX_TEXTO} caracteres")
    pantalla = _limpio(datos.get("pantalla"), MAX_PANTALLA)
    for campo in (texto, pantalla):
        motivo = _sensible(campo)
        if motivo:
            raise ErrorBuzon(f"No escribas datos de huéspedes, códigos ni claves ({motivo}). Cuéntalo sin esos datos.")
    return {"tipo": tipo, "texto": texto, "pantalla": pantalla}


def crear(perfil, nombre, datos):
    """Guarda una entrada nueva. El perfil y el nombre salen de la sesión, no del cuerpo de la petición. Devuelve su id."""
    col = _col()
    if col is None:
        raise ErrorBuzon("El buzón no está disponible ahora mismo", 503)
    limpio = validar(datos)
    clave = clave_persona(perfil.id, nombre)
    ahora = time.time()
    _comprobar_topes(clave, ahora)
    try:
        abiertas = sum(1 for d in col.stream() if (d.to_dict() or {}).get("estado") in ABIERTOS)
    except Exception as e:
        logger.error(f"[buzon] No se pudo contar el buzón: {e}")
        raise ErrorBuzon("El buzón no está disponible ahora mismo", 503)
    if abiertas >= TOPE_ABIERTAS:
        raise ErrorBuzon("El buzón está lleno por ahora. Avisa a Ione o Adrián.", 429)
    instante = datetime.now(timezone.utc)
    doc_id = instante.strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    doc = {**limpio, "ts": instante.isoformat(timespec="seconds"), "perfil": perfil.id, "nombre": str(nombre or "")[:40], "estado": "nuevo",
           "respuesta": "", "respondido_por": "", "respondido_ts": "", "actualizado": instante.isoformat(timespec="seconds")}
    try:
        col.document(doc_id).set(doc)
    except Exception as e:
        logger.error(f"[buzon] No se pudo guardar la entrada: {e}")
        raise ErrorBuzon("No se pudo guardar. Inténtalo de nuevo en un momento.", 503)
    _envios.setdefault(clave, []).append(ahora)
    _avisar(perfil, limpio["tipo"])
    return doc_id


def _avisar(perfil, tipo):
    """Aviso de negocio (sin tipo «sistema») con SOLO el tipo y el perfil: nunca el texto. En segundo plano y sin lanzar."""
    def _enviar():
        try:
            from services.whatsapp import enviar_whatsapp_callmebot
            enviar_whatsapp_callmebot(f"📬 ALCHOMES — Buzón de la app: nueva entrada ({TIPOS[tipo]}) del perfil {perfil.nombre}. Ábrela en la app (Buzón).")
        except Exception as e:
            logger.error(f"[buzon] No se pudo avisar de la entrada nueva: {e}")
    threading.Thread(target=_enviar, daemon=True).start()


def _publica(doc_id, d, completa):
    campos = ("ts", "tipo", "texto", "pantalla", "estado", "respuesta", "respondido_por", "respondido_ts")
    salida = {k: d.get(k, "") for k in campos}
    salida["id"] = doc_id
    if completa:   # solo el propietario ve quién la escribió
        salida["perfil"], salida["nombre"] = d.get("perfil", ""), d.get("nombre", "")
    return salida


def listar(perfil, nombre, todas=False, estado=None):
    """Las entradas, de la más reciente a la más antigua. `todas` (solo propietario): las de todos; si no, solo las de esta persona."""
    col = _col()
    if col is None:
        return []
    try:
        docs = [(d.id, d.to_dict() or {}) for d in col.stream()]
    except Exception as e:
        logger.error(f"[buzon] No se pudo leer el buzón: {e}")
        raise ErrorBuzon("El buzón no está disponible ahora mismo", 503)
    mia = clave_persona(perfil.id, nombre)
    filas = [(i, d) for i, d in docs
             if (todas or clave_persona(d.get("perfil"), d.get("nombre")) == mia) and (not estado or d.get("estado") == estado)]
    filas.sort(key=lambda x: x[1].get("ts", ""), reverse=True)
    return [_publica(i, d, todas) for i, d in filas[:TOPE_LISTA]]


def actualizar(doc_id, datos, por):
    """Cambia el estado y/o la respuesta de una entrada (solo el propietario: lo garantiza el permiso de la ruta)."""
    col = _col()
    if col is None:
        raise ErrorBuzon("El buzón no está disponible ahora mismo", 503)
    doc_id = str(doc_id or "")
    if not doc_id or "/" in doc_id or len(doc_id) > 40:
        raise ErrorBuzon("Entrada no válida")
    cambios = {}
    if datos.get("estado") is not None:
        if datos["estado"] not in ESTADOS:
            raise ErrorBuzon("Estado no válido")
        cambios["estado"] = datos["estado"]
    if datos.get("respuesta") is not None:
        respuesta = _limpio(datos["respuesta"], MAX_RESPUESTA)
        motivo = _sensible(respuesta)
        if motivo:
            raise ErrorBuzon(f"La respuesta no puede llevar datos de huéspedes, códigos ni claves ({motivo})")
        cambios["respuesta"] = respuesta
    if not cambios:
        raise ErrorBuzon("No hay nada que cambiar")
    try:
        ref = col.document(doc_id)
        actual = ref.get()
        if not getattr(actual, "exists", False):
            raise ErrorBuzon("No se encuentra esa entrada", 404)
        ahora = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if "respuesta" in cambios:
            cambios.update(respondido_por=str(por or "")[:40], respondido_ts=ahora)
        cambios["actualizado"] = ahora
        ref.update(cambios)
        return _publica(doc_id, {**(actual.to_dict() or {}), **cambios}, True)
    except ErrorBuzon:
        raise
    except Exception as e:
        logger.error(f"[buzon] No se pudo actualizar {doc_id}: {e}")
        raise ErrorBuzon("No se pudo guardar el cambio", 503)
