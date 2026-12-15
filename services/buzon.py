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


# ── Novedades: el propietario publica cada mejora o reparación desplegada y cada persona la ve (y la marca leída) ──────────────────────────────────────────
COLECCION_NOVEDADES = "buzon_novedades"
TIPOS_NOVEDAD = {"mejora": "✨ Mejora", "reparacion": "🔧 Reparación"}
MAX_TITULO = 120
MAX_NOVEDADES = 200


def _col_novedades():
    return config.db.collection(COLECCION_NOVEDADES) if config.db is not None else None


def _huella(perfil_id, nombre):
    import hashlib
    return hashlib.sha1(clave_persona(perfil_id, nombre).encode("utf-8")).hexdigest()[:12]


def _novedad_publica(doc_id, d, perfil, nombre):
    leida = _huella(perfil.id, nombre) in (d.get("leidas") or {})
    salida = {"id": doc_id, "ts": d.get("ts", ""), "titulo": d.get("titulo", ""), "texto": d.get("texto", ""), "tipo": d.get("tipo", ""), "leida": leida}
    if d.get("entrada_id"):
        salida["entrada_id"] = d["entrada_id"]
    if perfil.tiene("buzon.gestionar"):
        salida["perfiles"] = d.get("perfiles") or []
    return salida


def publicar_novedad(datos, por, avisar_perfil=None):
    """El propietario publica una novedad. `perfiles`: a quién va dirigida (el propietario siempre la ve). `entrada_id`: la entrada del buzón que la originó, que pasa a «hecho»."""
    col = _col_novedades()
    if col is None:
        raise ErrorBuzon("El buzón no está disponible ahora mismo", 503)
    tipo = str(datos.get("tipo") or "").strip()
    if tipo not in TIPOS_NOVEDAD:
        raise ErrorBuzon("Elige el tipo: mejora o reparacion")
    titulo = " ".join(str(datos.get("titulo") or "").split())[:MAX_TITULO]
    texto = _limpio(datos.get("texto"), MAX_TEXTO)
    if len(titulo) < 5 or len(texto) < 5:
        raise ErrorBuzon("Hace falta un título y una explicación en lenguaje llano")
    for campo in (titulo, texto):
        motivo = _sensible(campo)
        if motivo:
            raise ErrorBuzon(f"La novedad no puede llevar datos de huéspedes, códigos ni claves ({motivo})")
    from services import accesos
    pedidos = datos.get("perfiles") or ["propietario"]
    if not isinstance(pedidos, list) or any(p not in accesos.PERFILES for p in pedidos):
        raise ErrorBuzon("Perfiles no válidos")
    perfiles = sorted(set(pedidos) | {"propietario"})
    entrada_id = str(datos.get("entrada_id") or "")
    instante = datetime.now(timezone.utc)
    doc_id = instante.strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    if entrada_id:
        entrada = _col().document(entrada_id)
        if not getattr(entrada.get(), "exists", False):
            raise ErrorBuzon("No se encuentra la entrada del buzón que originó la novedad", 404)
    doc = {"ts": instante.isoformat(timespec="seconds"), "titulo": titulo, "texto": texto, "tipo": tipo, "perfiles": perfiles, "entrada_id": entrada_id,
           "publicado_por": str(por or "")[:40], "leidas": {}}
    try:
        col.document(doc_id).set(doc)
        if entrada_id:
            entrada.update({"estado": "hecho", "novedad_id": doc_id, "actualizado": doc["ts"]})
    except Exception as e:
        logger.error(f"[buzon] No se pudo publicar la novedad: {e}")
        raise ErrorBuzon("No se pudo guardar la novedad", 503)
    if datos.get("avisar"):
        _avisar_novedad(titulo)
    return doc_id


def _avisar_novedad(titulo):
    def _enviar():
        try:
            from services.whatsapp import enviar_whatsapp_callmebot
            enviar_whatsapp_callmebot(f"📬 ALCHOMES — Novedad en la app: {titulo}. Ábrela en el Buzón.")
        except Exception as e:
            logger.error(f"[buzon] No se pudo avisar de la novedad: {e}")
    threading.Thread(target=_enviar, daemon=True).start()


def listar_novedades(perfil, nombre, solo_no_leidas=False):
    """Las novedades que le corresponden a esta persona (el propietario, todas), de la más reciente a la más antigua."""
    col = _col_novedades()
    if col is None:
        return []
    try:
        docs = [(d.id, d.to_dict() or {}) for d in col.stream()]
    except Exception as e:
        logger.error(f"[buzon] No se pudieron leer las novedades: {e}")
        raise ErrorBuzon("El buzón no está disponible ahora mismo", 503)
    docs = [(i, d) for i, d in docs if perfil.id in (d.get("perfiles") or []) or perfil.tiene("buzon.gestionar")]
    docs.sort(key=lambda x: x[1].get("ts", ""), reverse=True)
    filas = [_novedad_publica(i, d, perfil, nombre) for i, d in docs[:MAX_NOVEDADES]]
    return [f for f in filas if not f["leida"]] if solo_no_leidas else filas


def marcar_leidas(perfil, nombre, ids=None):
    """Marca como leídas las novedades indicadas (o todas las de esta persona si `ids` es None). Devuelve cuántas cambió."""
    col = _col_novedades()
    if col is None:
        raise ErrorBuzon("El buzón no está disponible ahora mismo", 503)
    huella, ahora, cambiadas = _huella(perfil.id, nombre), datetime.now(timezone.utc).isoformat(timespec="seconds"), 0
    for fila in listar_novedades(perfil, nombre, solo_no_leidas=True):
        if ids is not None and fila["id"] not in ids:
            continue
        try:
            ref = col.document(fila["id"])
            leidas = dict((ref.get().to_dict() or {}).get("leidas") or {})
            leidas[huella] = ahora
            ref.update({"leidas": leidas})
            cambiadas += 1
        except Exception as e:
            logger.error(f"[buzon] No se pudo marcar leída {fila['id']}: {e}")
    return cambiadas
