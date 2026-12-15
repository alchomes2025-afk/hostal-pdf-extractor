"""
services/operativa_kb.py — Base de conocimiento de la operativa de gestión (lo que sabe Ione sobre el puesto de gestora del hostal).

La consulta el asistente (herramienta `buscar_operativa`), la pestaña «Operativa de Gestión» (tareas diarias) y el Entrenamiento que la va llenando. En la fase 4 solo
se LEE (buscar y listar); el alta, la edición y la revisión llegan en las fases 5 y 6.

Cada entrada es un documento de Firestore, colección `kb_operativa`:
  tipo        «tarea» (tarea diaria, con pasos), «faq» (pregunta frecuente de huéspedes), «telefono» (contactos), «escalado» (qué hacer y a quién avisar en un tipo de
              problema), «proceso» (otros procedimientos: llamadas, vending, plataformas…)
  titulo      nombre corto
  contenido   el texto completo (pasos, qué comprobar, a quién avisar, datos a dar…)
  propiedad   «hostal», «primavera» o vacío (vale para todo). Lo de la Casa de la Primavera solo lo ven (y lo usa el asistente) quien tenga acceso a esa propiedad.
  etiquetas   palabras clave para buscar
  orden       para ordenar las tareas del día
  estado      «borrador» (recién aprendido, pendiente de revisar) o «aprobado» (el asistente SOLO usa las aprobadas)
  actualizado, editado_por

Sin Firestore, o sin entradas aprobadas, la búsqueda devuelve vacío y el asistente dice que eso todavía no está recogido (no inventa procedimientos).
Nada de lo de aquí lanza excepción hacia arriba.
"""
import json
import logging
import os
import re
import time
import unicodedata
import uuid
from datetime import datetime, timezone

import config

logger = logging.getLogger(__name__)

COLECCION = "kb_operativa"
TIPOS = ("tarea", "faq", "telefono", "escalado", "proceso")
TIPO_SISTEMA = "sistema"      # conocimiento del sistema (cómo funciona, avisos, incidencias…): lo ven SOLO los perfiles de su campo `perfiles`, y no sale en buscar_operativa ni en la pestaña Operativa
TIPOS_EDITABLES = TIPOS + (TIPO_SISTEMA,)
RUTA_BORRADORES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kb_sistema_borradores.json")
MAX_RESULTADOS = 3
MAX_CHARS_ENTRADA = 1500      # lo que se le da al modelo de cada entrada (cuida los tokens por minuto de Groq)
_CACHE_SEG = 60
_cache = {"hasta": 0.0, "entradas": []}


def _norm(texto):
    sin_tildes = unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode()
    return sin_tildes.lower()


def _palabras(texto):
    """Palabras de 3 o más letras, sin tildes, y sin las más comunes."""
    ruido = {"que", "los", "las", "una", "uno", "unos", "unas", "del", "con", "por", "para", "como", "cual", "cuando", "donde", "hay", "hacer", "tengo", "debo", "puedo"}
    limpio = "".join(c if c.isalnum() else " " for c in _norm(texto))
    return [p for p in limpio.split() if len(p) >= 3 and p not in ruido]


PROPIEDADES = ("", "hostal", "primavera")


def entradas(estado="aprobado", forzar=False, primavera=True):
    """Las entradas con ese estado (None = todas), ordenadas por `orden` y título. [] si no hay Firestore. Sin `primavera`, sin las de La Casa de la Primavera."""
    if forzar or time.time() >= _cache["hasta"]:
        if config.db is None:
            return []
        try:
            todas = []
            for doc in config.db.collection(COLECCION).stream():
                d = doc.to_dict() or {}
                d["id"] = doc.id
                todas.append(d)
            _cache.update(hasta=time.time() + _CACHE_SEG, entradas=todas)
        except Exception as e:
            logger.error(f"[operativa_kb] No se pudo leer la base de conocimiento: {e}")
            return []
    resultado = [d for d in _cache["entradas"] if (estado is None or d.get("estado") == estado) and (primavera or d.get("propiedad") != "primavera")]
    return sorted(resultado, key=lambda d: (d.get("orden") if isinstance(d.get("orden"), (int, float)) else 9999, _norm(d.get("titulo"))))


def olvidar_cache():
    _cache["hasta"] = 0.0


def _puntos(entrada, palabras):
    titulo, etiquetas, contenido = _norm(entrada.get("titulo")), _norm(" ".join(entrada.get("etiquetas") or [])), _norm(entrada.get("contenido"))
    puntos = 0
    for p in palabras:
        puntos += 3 * (p in titulo) + 2 * (p in etiquetas) + (p in contenido)
    return puntos


def buscar(consulta, tipo=None, limite=MAX_RESULTADOS, primavera=True):
    """Las entradas APROBADAS que mejor responden a la consulta: [{tipo, titulo, contenido}], de más a menos relevante. Vacío si nada coincide."""
    palabras = _palabras(consulta)
    if not palabras:
        return []
    candidatas = [e for e in entradas("aprobado", primavera=primavera) if e.get("tipo") != TIPO_SISTEMA and (tipo is None or e.get("tipo") == tipo)]
    puntuadas = sorted(((_puntos(e, palabras), e) for e in candidatas), key=lambda x: -x[0])
    return [{"tipo": e.get("tipo"), "titulo": e.get("titulo"), "contenido": str(e.get("contenido") or "")[:MAX_CHARS_ENTRADA]}
            for puntos, e in puntuadas[:limite] if puntos > 0]


def temas(primavera=True):
    """Títulos de lo aprobado, para que el asistente sepa qué hay si la búsqueda no encuentra nada."""
    return [{"tipo": e.get("tipo"), "titulo": e.get("titulo")} for e in entradas("aprobado", primavera=primavera) if e.get("tipo") != TIPO_SISTEMA][:60]


# ── Edición (solo el propietario, fase 5) ─────────────────────────────────────

class ErrorKB(Exception):
    def __init__(self, mensaje, status=400):
        super().__init__(mensaje)
        self.status = status


ESTADOS = ("borrador", "aprobado")


def validar(datos):
    """Limpia y valida una entrada que llega del editor. Lanza ErrorKB con un mensaje legible."""
    tipo = str(datos.get("tipo") or "")
    if tipo not in TIPOS_EDITABLES:
        raise ErrorKB("Elige el tipo de entrada")
    titulo = " ".join(str(datos.get("titulo") or "").split())
    if not 2 <= len(titulo) <= 120:
        raise ErrorKB("El título debe tener entre 2 y 120 caracteres")
    contenido = str(datos.get("contenido") or "").strip()
    if not contenido:
        raise ErrorKB("Escribe el contenido")
    if len(contenido) > 8000:
        raise ErrorKB("El contenido es demasiado largo (máximo 8000 caracteres)")
    etiquetas = datos.get("etiquetas") or []
    if isinstance(etiquetas, str):
        etiquetas = [x.strip() for x in etiquetas.replace(";", ",").split(",")]
    etiquetas = [" ".join(str(x).split())[:40] for x in etiquetas if str(x).strip()][:15]
    estado = datos.get("estado") if datos.get("estado") in ESTADOS else "borrador"
    try:
        orden = int(datos.get("orden")) if datos.get("orden") not in (None, "") else 1000
    except (TypeError, ValueError):
        raise ErrorKB("El orden debe ser un número")
    propiedad = datos.get("propiedad") if datos.get("propiedad") in PROPIEDADES else ""
    limpio = {"tipo": tipo, "titulo": titulo, "contenido": contenido, "etiquetas": etiquetas, "estado": estado, "orden": orden, "propiedad": propiedad}
    if tipo == TIPO_SISTEMA:
        from services.accesos import PERFILES
        perfiles = datos.get("perfiles") or []
        if isinstance(perfiles, str):
            perfiles = [x.strip() for x in perfiles.split(",")]
        limpio["perfiles"] = [p for p in dict.fromkeys(perfiles) if p in PERFILES]
        if not limpio["perfiles"]:
            raise ErrorKB("Indica a qué perfiles va dirigida esta entrada del sistema")
    # El filtro anti-secretos vale para TODOS los tipos (PIN, códigos, claves, tokens, enlaces con token); solo «telefono» puede llevar teléfonos y correos (proveedores).
    motivo = texto_sospechoso(f"{titulo}\n{contenido}\n{' '.join(etiquetas)}", permitir_contacto=(tipo == "telefono"))
    if motivo:
        raise ErrorKB(f"Esta entrada no se puede guardar: {motivo}. Quita ese dato (los PIN, códigos y claves no se guardan aquí).")
    return limpio


# Lo que NUNCA debe entrar en el conocimiento del sistema: claves, tokens, PIN, códigos o valores de variables de entorno.
_PATRONES_SECRETO = (
    (re.compile(r"whsec_|\bBearer\s|\bgsk_|\bsk-[A-Za-z0-9]|api[_ -]?key\s*[:=]", re.IGNORECASE), "parece una clave o un token"),
    (re.compile(r"(?<![\w.:/-])\d{4,6}(?![\w.:/-])"), "lleva un número de 4 a 6 cifras (¿un PIN o un código?)"),
    (re.compile(r"[A-Za-z0-9_\-]{28,}"), "lleva una cadena larga que parece un token"),
    (re.compile(r"[?&;](?:token|access_token|key|api_?key|apikey|secret|sig|signature|pin|password|pwd|code)=[^\s&]{3,}", re.IGNORECASE), "lleva un enlace con un token o una clave"),
    (re.compile(r"\b(?:pin|c[oó]digo|clave|contrase[ñn]a|password)\b[^.\n]{0,30}?(?:\bes\b|:|=)\s*(?=[A-Za-z0-9#*]*\d)[A-Za-z0-9#*]{4,}", re.IGNORECASE), "parece decir un PIN, código o clave"),
)
_PATRON_CONTACTO = (re.compile(r"\+\d{8,}|\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "lleva un teléfono o un correo")


def texto_sospechoso(texto, permitir_contacto=False):
    """Motivo (texto) si el texto parece llevar un secreto o un dato personal; None si está limpio. Incluye cualquier valor real de las variables de Render de códigos y claves."""
    for patron, motivo in _PATRONES_SECRETO + (() if permitir_contacto else (_PATRON_CONTACTO,)):
        if patron.search(texto):
            return motivo
    from services.diagnosticos import VARIABLES_OBSERVADAS
    for nombre in VARIABLES_OBSERVADAS + ("API_TOKEN", "TEST_TOKEN", "PIN_PROPIETARIO", "PIN_GESTOR", "PIN_GESTOR_PRIMAVERA", "PIN_SUSTITUTO"):
        valor = os.environ.get(nombre, "").strip()
        if len(valor) >= 4 and valor.lower() in texto.lower():
            return "contiene el valor de una variable secreta del sistema"
    return None


def _doc_id(valor):
    valor = str(valor or "")
    return valor if re.fullmatch(r"[A-Za-z0-9_-]{4,40}", valor) else ""


def guardar(datos, usuario=""):
    """Crea o actualiza una entrada. Devuelve su id. Un borrador pasa a aprobado solo si quien lo guarda lo marca (el propietario)."""
    if config.db is None:
        raise ErrorKB("La base de conocimiento no está disponible ahora mismo", 503)
    doc_id = _doc_id(datos.get("id")) or uuid.uuid4().hex[:12]
    if datos.get("tipo") == TIPO_SISTEMA and "perfiles" not in datos:   # el editor no los muestra: al editar se conservan los que ya tenía
        previa = una(doc_id, solo_aprobada=False)
        if previa:
            datos = {**datos, "perfiles": previa.get("perfiles") or []}
    limpio = validar(datos)
    limpio.update(actualizado=datetime.now(timezone.utc).isoformat(timespec="seconds"), editado_por=str(usuario or "")[:40])
    try:
        config.db.collection(COLECCION).document(doc_id).set(limpio)
    except Exception as e:
        logger.error(f"[operativa_kb] No se pudo guardar la entrada {doc_id}: {e}")
        raise ErrorKB("No se ha podido guardar. Inténtalo de nuevo.", 502)
    olvidar_cache()
    return doc_id


def borrar(doc_id):
    if config.db is None:
        raise ErrorKB("La base de conocimiento no está disponible ahora mismo", 503)
    doc_id = _doc_id(doc_id)
    if not doc_id:
        raise ErrorKB("Entrada desconocida", 404)
    try:
        config.db.collection(COLECCION).document(doc_id).delete()
    except Exception as e:
        logger.error(f"[operativa_kb] No se pudo borrar la entrada {doc_id}: {e}")
        raise ErrorKB("No se ha podido borrar. Inténtalo de nuevo.", 502)
    olvidar_cache()


def una(doc_id, solo_aprobada=True, primavera=True):
    """La entrada completa (con su id) o None."""
    doc_id = _doc_id(doc_id)
    for e in entradas(None, forzar=True, primavera=primavera):
        if e["id"] == doc_id and (not solo_aprobada or e.get("estado") == "aprobado"):
            return e
    return None


def buscar_sistema(consulta, perfil, limite=MAX_RESULTADOS, primavera=True):
    """Entradas APROBADAS del conocimiento del sistema que ese PERFIL puede ver y que mejor responden: [{titulo, contenido}]. Vacío si nada coincide."""
    palabras = _palabras(consulta)
    if not palabras or not perfil:
        return []
    candidatas = [e for e in entradas("aprobado", primavera=primavera) if e.get("tipo") == TIPO_SISTEMA and perfil in (e.get("perfiles") or [])]
    puntuadas = sorted(((_puntos(e, palabras), e) for e in candidatas), key=lambda x: -x[0])
    return [{"titulo": e.get("titulo"), "contenido": str(e.get("contenido") or "")[:MAX_CHARS_ENTRADA]} for puntos, e in puntuadas[:limite] if puntos > 0]


def temas_sistema(perfil, primavera=True):
    return [e.get("titulo") for e in entradas("aprobado", primavera=primavera) if e.get("tipo") == TIPO_SISTEMA and perfil in (e.get("perfiles") or [])][:40]


def importar_borradores(usuario=""):
    """Carga las entradas de services/kb_sistema_borradores.json como BORRADOR. No pisa el TEXTO de nada que ya exista (aprobado, borrador o editado).
    Sí ajusta el campo `perfiles` de las existentes (tipo sistema) a lo que dicen las semillas, con una regla prudente: quitar perfiles (restringir) se aplica siempre;
    ampliarlos solo si el texto aprobado sigue siendo idéntico al de la semilla (nadie lo ha editado). Devuelve {"creadas", "existentes", "perfiles_actualizados", "perfiles_pendientes"}."""
    if config.db is None:
        raise ErrorKB("La base de conocimiento no está disponible ahora mismo", 503)
    with open(RUTA_BORRADORES, encoding="utf-8") as f:
        semillas = json.load(f)
    previas = {e["id"]: e for e in entradas(None, forzar=True)}
    existentes = set(previas)
    creadas, actualizados, pendientes = [], [], []
    for s in semillas:
        doc_id = _doc_id(s.get("id"))
        if doc_id in existentes:
            previa = previas[doc_id]
            if previa.get("tipo") == TIPO_SISTEMA and sorted(previa.get("perfiles") or []) != sorted(s.get("perfiles") or []):
                nuevos = list(s.get("perfiles") or [])
                restringe = set(nuevos) <= set(previa.get("perfiles") or [])
                if restringe or str(previa.get("contenido") or "").strip() == str(s.get("contenido") or "").strip():
                    try:
                        config.db.collection(COLECCION).document(doc_id).update({"perfiles": nuevos, "actualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"), "editado_por": str(usuario or "")[:40]})
                    except Exception as e:
                        logger.error(f"[operativa_kb] No se pudieron ajustar los perfiles de {doc_id}: {e}")
                        raise ErrorKB("No se ha podido importar. Inténtalo de nuevo.", 502)
                    actualizados.append(doc_id)
                else:
                    pendientes.append(doc_id)   # el texto aprobado ya no es el de la semilla: ampliar a más perfiles lo decide quien lo revisa
            continue
        if not doc_id:
            continue
        limpio = validar({**s, "tipo": TIPO_SISTEMA, "estado": "borrador"})
        limpio.update(actualizado=datetime.now(timezone.utc).isoformat(timespec="seconds"), editado_por=str(usuario or "")[:40])
        try:
            config.db.collection(COLECCION).document(doc_id).set(limpio)
        except Exception as e:
            logger.error(f"[operativa_kb] No se pudo importar la entrada {doc_id}: {e}")
            raise ErrorKB("No se ha podido importar. Inténtalo de nuevo.", 502)
        creadas.append(doc_id)
    olvidar_cache()
    return {"creadas": len(creadas), "existentes": len(semillas) - len(creadas), "perfiles_actualizados": actualizados, "perfiles_pendientes": pendientes}


def indice(primavera=True):
    """Lo aprobado, agrupado por tipo, solo con id y título: es lo que enseña la pestaña Operativa de Gestión."""
    grupos = {t: [] for t in TIPOS}
    for e in entradas("aprobado", primavera=primavera):
        if e.get("tipo") in grupos:
            grupos[e["tipo"]].append({"id": e["id"], "titulo": e.get("titulo")})
    return grupos

