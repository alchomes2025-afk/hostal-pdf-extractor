"""
config.py — Configuración central: variables de entorno, constantes de
habitaciones/RPV, cliente de Firestore y reservas ficticias de prueba.

Todo lo que antes vivía como globals sueltos al principio de app.py se
centraliza aquí para que el resto de módulos (services/, routes/) importen
desde un único sitio.
"""
import os
import json
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════════════════
# FIRESTORE — Histórico de interacciones y conversaciones por reserva
# ════════════════════════════════════════════════════════════════════════════
FIRESTORE_CREDENTIALS_JSON = os.environ.get("FIRESTORE_CREDENTIALS_JSON", "")
db = None
firestore = None
if FIRESTORE_CREDENTIALS_JSON:
    try:
        from google.cloud import firestore
        from google.oauth2 import service_account
        _cred_info = json.loads(FIRESTORE_CREDENTIALS_JSON)
        _credentials = service_account.Credentials.from_service_account_info(_cred_info)
        db = firestore.Client(credentials=_credentials, project=_cred_info.get("project_id"))
        logger.info("[Firestore] Cliente inicializado correctamente")
    except Exception as e:
        logger.error(f"[Firestore] Error inicializando cliente: {e}")
        db = None
else:
    logger.warning("[Firestore] FIRESTORE_CREDENTIALS_JSON no configurada — histórico desactivado")


API_TOKEN            = os.environ.get("API_TOKEN", "")
TEST_TOKEN           = os.environ.get("TEST_TOKEN", "test1234")
# ── WhatsApp CallMeBot ──────────────────────────────────────────────────────
# CALLMEBOT_PHONE  : número en formato internacional sin '+' (ej: 34644597897)
# CALLMEBOT_API_KEY: obtenida enviando "I allow callmebot to send me messages"
#                   al número +34 644 59 78 97 por WhatsApp
CALLMEBOT_PHONE     = os.environ.get("CALLMEBOT_PHONE", "")
CALLMEBOT_API_KEY   = os.environ.get("CALLMEBOT_API_KEY", "")
CALLMEBOT_PHONE_2   = os.environ.get("CALLMEBOT_PHONE_2", "")
CALLMEBOT_API_KEY_2 = os.environ.get("CALLMEBOT_API_KEY_2", "")

# ── Beds24 API (envío de código de puerta vía Booking.com Messages) ────────
# BEDS24_REFRESH_TOKEN se obtiene una vez intercambiando un invite code
# (Settings > Marketplace > API en Beds24) por GET /authentication/setup
BEDS24_REFRESH_TOKEN = os.environ.get("BEDS24_REFRESH_TOKEN", "")
BEDS24_PROPERTY_ID   = os.environ.get("BEDS24_PROPERTY_ID", "339751")  # ALC Homes San Blas
BEDS24_PROPERTY_ID_CASA_PRIMAVERA = os.environ.get("BEDS24_PROPERTY_ID_CASA_PRIMAVERA", "349341")
# Lista de TODAS las propiedades en las que buscar una reserva por su número —
# el huésped no indica de qué propiedad es, así que el sistema las recorre todas.
BEDS24_PROPERTY_IDS  = [BEDS24_PROPERTY_ID, BEDS24_PROPERTY_ID_CASA_PRIMAVERA]
BEDS24_API_BASE      = "https://beds24.com/api/v2"

# PINs de acceso por habitación (se editan solo aquí, en Render → Environment)
PIN_HABITACION_2 = os.environ.get("PIN_HABITACION_2", "")  # Playa del Albir
PIN_HABITACION_3 = os.environ.get("PIN_HABITACION_3", "")  # Cala del Moraig
PIN_DOBLE        = os.environ.get("PIN_DOBLE", "")         # Playa de la Fossá
PIN_DELUXE       = os.environ.get("PIN_DELUXE", "")        # Cala Coveta Fumá
PIN_CASA_PRIMAVERA = os.environ.get("PIN_CASA_PRIMAVERA", "")  # Código del cajetín de llaves: solo de la variable de entorno de Render (sin valor por defecto)
# Códigos COMUNES de acceso (no de una habitación): puerta de la calle del hostal y entrada a la urbanización de La Casa de la Primavera.
# Solo cifras, sin almohadilla. /check-in los entrega únicamente al huésped alojado (`codigos_comunes`). SIN valor por defecto: solo salen de las
# variables de entorno PIN_PORTAL y CODIGO_URBANIZACION de Render. Si faltan, /check-in no los entrega, los correos de emergencia no se redactan
# (un correo con códigos a medias es peor que ninguno) y el watchdog lo avisa.
CODIGO_PORTAL = os.environ.get("PIN_PORTAL", "")
CODIGO_URBANIZACION = os.environ.get("CODIGO_URBANIZACION", "")
# Wifi que /check-in entrega, junto a los códigos comunes, solo al huésped alojado. El nombre de la red puede quedar por defecto; la CLAVE sale
# solo de variables de entorno (WIFI_CLAVE_HOSTAL, WIFI_CLAVE_CASA): sin ella el wifi de esa propiedad no se entrega.
WIFI_SSID_HOSTAL = os.environ.get("WIFI_SSID_HOSTAL", "ALCHOMES")
WIFI_CLAVE_HOSTAL = os.environ.get("WIFI_CLAVE_HOSTAL", "")
WIFI_SSID_CASA = os.environ.get("WIFI_SSID_CASA", "Livebox6s-3D26")
WIFI_CLAVE_CASA = os.environ.get("WIFI_CLAVE_CASA", "")

# Configuración de las habitaciones: roomId de Beds24 → nombre + PIN.
ROOM_CONFIG = {
    "702397": {"nombre": "Playa Lanuza",       "pin": None},
    "702398": {"nombre": "Playa del Albir",    "pin": PIN_HABITACION_2},
    "702399": {"nombre": "Cala del Moraig",    "pin": PIN_HABITACION_3},
    # Cerradura electrónica averiada (sep 2026) — pin a None a propósito, igual
    # que Playa Lanuza, para que la web de check-in muestre el aviso de "código
    # no funciona, la habitación estará abierta" en vez de un código inválido.
    # PIN_DOBLE se deja sin usar aquí (no se borra) por si se repara y hay que
    # volver a activarlo sin más que restaurar esta línea a "pin": PIN_DOBLE.
    "702396": {"nombre": "Playa de la Fossá",  "pin": None},
    # Cala Coveta Fumá (Hab 5), desde 2026-12-14: sin código, igual que Lanuza y Fossá (decidido por Adrián): la web de check-in muestra el aviso de
    # "código no funciona, la habitación estará abierta". PIN_DELUXE queda sin usar (no se borra) por si se restaura: volver a "pin": PIN_DELUXE.
    "702395": {"nombre": "Cala Coveta Fumá",   "pin": None},
    # La Casa de la Primavera — Gran Alacant (propiedad Beds24 349341).
    # "pin" aquí es el código del cajetín de llaves (no una cerradura electrónica).
    "720841": {"nombre": "La Casa de la Primavera", "pin": PIN_CASA_PRIMAVERA},
}

# ── Links de registroparteviajeros.com por room_id de Beds24 ─────────────
RPV_LINKS = {
    "702397": "https://app.registroparteviajeros.com/propiedad/hliPDoDTb9",  # Hab 1 · Playa Lanuza
    "702398": "https://app.registroparteviajeros.com/propiedad/CgbPrarDLi",  # Hab 2 · Playa del Albir
    "702399": "https://app.registroparteviajeros.com/propiedad/d1ydBdUSOr",  # Hab 3 · Cala del Moraig
    "702396": "https://app.registroparteviajeros.com/propiedad/MRgkbMeAt7",  # Hab 4 · Playa de la Fossá
    "702395": "https://app.registroparteviajeros.com/propiedad/YQGCsngJaN",  # Hab 5 · Cala Coveta Fumá
    "720841": "https://app.registroparteviajeros.com/propiedad/pLXSG3umvq",  # La Casa de la Primavera
}

# ── Configuración: API de registroparteviajeros ───────────────────────
RPV_API_KEY = os.environ.get("RPV_API_KEY", "")  # Cuenta RPV del hostal (ALC Homes San Blas)
RPV_API_KEY_CASA_PRIMAVERA = os.environ.get("RPV_API_KEY_CASA_PRIMAVERA", "")  # Cuenta RPV distinta, propia de La Casa de la Primavera
RPV_API_URL = "https://app.registroparteviajeros.com/api/v1/usuarios"
# Estado del parte por rango de fechas de entrada (incluidas las futuras), sin datos
# personales: es el endpoint que usa el backend desde 2026-10-07 (services/rpv.py).
RPV_PARTES_URL = RPV_API_URL.rsplit("/", 1)[0] + "/partes"

# Mapeo: room_id de Beds24 → prop_id real de registroparteviajeros
# (se obtiene de la sección API → Código de Propiedad del panel de RPV)
RPV_PROPERTY_MAP = {
    "702397": "prop_W17mVBrVyrGinzWt4VvGmw",   # Playa Lanuza        (Hab 1)
    "702398": "prop_W17mVBrVyrGinzWs_jN1-Q",   # Playa del Albir     (Hab 2)
    "702399": "prop_W17mVBrVyrGinzWj80wzxw",    # Cala del Moraig     (Hab 3)
    "702396": "prop_W17mVBrVyrGinzWivGS55Q",    # Playa de la Fossá   (Hab 4)
    "702395": "prop_W17mVBrVyrGinzWhTOByeA",    # Cala Coveta Fumá    (Hab 5)
    "720841": "prop_W1w0u47vzIWL-biD4feb1Q",    # La Casa de la Primavera
}

# Mapeo: room_id → qué API key de RPV usar (algunas propiedades tienen cuenta
# de RPV propia, distinta de la del hostal). Si un room_id no aparece aquí,
# se usa RPV_API_KEY (la cuenta del hostal) por defecto.
RPV_API_KEY_MAP = {
    "720841": RPV_API_KEY_CASA_PRIMAVERA,  # La Casa de la Primavera — cuenta RPV propia
}

GROQ_API_KEY    = os.environ.get("GROQ_API_KEY", "")
# Tres cuentas de Groq separadas (el cupo por minuto es por cuenta; el 17-oct el trabajo interno agotó el de la de los huéspedes):
#   GROQ_API_KEY          → los HUÉSPEDES del cliente (chat de la web de check-in).
#   GROQ_API_KEY_GESTION  → la GESTIÓN del cliente: asistente de la app de gestión y lectura de facturas (cada cliente tendrá la suya).
#   (La cuenta INTERNA de HostalFácil —desarrollo y pruebas— no la lee el backend de ningún cliente: no hay variable para ella.)
GROQ_API_KEY_GESTION = os.environ.get("GROQ_API_KEY_GESTION", "")
# Dirección de la aplicación web del «conector» (Apps Script de la cuenta de la plataforma que se ejecuta con la identidad del CLIENTE y le crea
# su carpeta «HostalFácil-Gestión» en su Drive la primera vez que usa las facturas). Ver services/drive_cliente.py.
CONECTOR_URL = os.environ.get("CONECTOR_URL", "")
# PIN que teclea el personal SIN PIN de administrador para enviar desde el asistente el correo con los códigos de acceso (el administrador
# no lo necesita y el asistente se lo da si lo pide). Se puede cambiar con la variable de entorno de Render.
PIN_ENVIO_CODIGOS = os.environ.get("PIN_ENVIO_CODIGOS", "1432")
# PIN del botón «Desglose» de Finanzas (reparto de la comisión de gestión de ALC Homes entre Ione, Adrián y Conchi).
PIN_DESGLOSE_GESTION = os.environ.get("PIN_DESGLOSE_GESTION", "1379")
# PIN de la limpiadora de La Casa de la Primavera: solo abre su calendario (ocupado/libre) para marcar incidencias de limpieza.
PIN_LIMPIEZA = os.environ.get("PIN_LIMPIEZA", "4268")
GROQ_API_URL    = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL_PRI  = "openai/gpt-oss-120b"
GROQ_MODEL_FALL = "openai/gpt-oss-20b"
# Modelo de VISIÓN de Groq para leer facturas escaneadas o escritas a mano (sin capa de texto). Vacío = se elige solo entre los que ofrece la cuenta.
GROQ_MODEL_VISION = os.environ.get("GROQ_MODEL_VISION", "")

# ── Configuración: envío de email vía Apps Script (Gmail API) ─────────────
# Para avisos que Beds24 no puede mandar automáticamente (Hostelworld no
# soporta plantillas preprogramadas de mensajes) — ver services/email_send.py
# y services/hostelworld_avisos.py.
# No se usa SMTP directo (Render bloquea el tráfico saliente en planes
# básicos): se reutiliza el proyecto de Apps Script "ALC Homes — Identificación de
# reservas" (cuenta alchomes2025guest@gmail.com, ya autorizado con Gmail),
# al que se le añadió un doPost(e) que llama a GmailApp.sendEmail — ver
# [[apps-script-orquestador]] en memoria. APPS_SCRIPT_EMAIL_SECRET debe
# coincidir exactamente con el SECRET_ESPERADO puesto en ese script.
APPS_SCRIPT_EMAIL_URL    = os.environ.get("APPS_SCRIPT_EMAIL_URL", "")
APPS_SCRIPT_EMAIL_SECRET = os.environ.get("APPS_SCRIPT_EMAIL_SECRET", "")

# ── Enlace personal de acceso a la web de check-in ─────────────────────────
# Clave secreta con la que se firman los enlaces `?t=<token>` (services/acceso_enlace.py). Sin ella no hay
# enlaces personales ni formulario de correo y todo funciona como antes. Debe ser larga y aleatoria; cambiarla
# invalida los enlaces ya enviados.
CHECKIN_LINK_SECRET = os.environ.get("CHECKIN_LINK_SECRET", "")

# ── Canales de respaldo de los avisos internos ─────────────────────────────
# CallMeBot (WhatsApp) es gratuito y lo mantiene una sola persona: puede aceptar un mensaje («queued») y no entregarlo.
# Por eso cada aviso sale además, si están configurados, por Telegram (bot propio: TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID,
# uno o varios ids separados por comas) y/o por correo (AVISOS_EMAIL, una o varias direcciones separadas por comas, enviado con
# el Gmail del buzón de huéspedes). Si WhatsApp falla pero un respaldo llega, el aviso cuenta como enviado.
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID   = os.environ.get("TELEGRAM_CHAT_ID", "")
# Chats de Telegram (ids separados por comas) que reciben SOLO los avisos de funcionamiento del sistema (fallos, recuperaciones, tokens,
# CallMeBot caído…) y ninguno de reservas. Pueden estar también en TELEGRAM_CHAT_ID: aquí mandan. El número 2 de CallMeBot hace lo mismo
# por WhatsApp (no necesita variable: services/whatsapp.py).
TELEGRAM_CHAT_ID_SOLO_SISTEMA = os.environ.get("TELEGRAM_CHAT_ID_SOLO_SISTEMA", "")
AVISOS_EMAIL       = os.environ.get("AVISOS_EMAIL", "")
# Nombre del cliente que sale en la cabecera de los avisos por Telegram y correo («📍 HostalFácil · ALC Homes · …»).
AVISOS_CLIENTE     = os.environ.get("AVISOS_CLIENTE", "ALC Homes")

# ── Puente de la plataforma (HostalFácil): Drive y correo de los avisos ───────
# Un Apps Script de la cuenta de la PLATAFORMA (hostalfacil@gmail.com) publicado como aplicación web (puente_hostalfacil.js).
# Hace de intermediario para lo que el servidor no puede hacer solo: leer (OCR) y guardar facturas en las carpetas de Drive
# que cada cliente comparte con esa cuenta, y enviar los avisos internos por correo desde esa cuenta (respaldo de WhatsApp).
# PUENTE_SECRETO = la propiedad SECRETO del script. FACTURAS_DRIVE_RAIZ_ALC = id de la carpeta de facturas de ALC Homes
# (lo que va tras /folders/ en su enlace de Drive). Sin PUENTE_URL/PUENTE_SECRETO los avisos por correo salen por el
# buzón de huéspedes, como hasta ahora, y la subida de facturas se muestra desactivada en la app.
PUENTE_URL        = os.environ.get("PUENTE_URL", "")
PUENTE_SECRETO    = os.environ.get("PUENTE_SECRETO", "")
FACTURAS_DRIVE_RAIZ_ALC = os.environ.get("FACTURAS_DRIVE_RAIZ_ALC", "")

# ── Calendarios iCal de Beds24 (los que importa RPV) ──────────────────────
# Los 6 enlaces (uno por habitación) que están pegados en las fichas de RPV,
# separados por comas, puntos y coma, espacios o saltos de línea. Llevan un token: secreto,
# solo en Render → Environment. Se vigilan desde /watchdog (services/ical_beds24.py).
BEDS24_ICAL_URLS = os.environ.get("BEDS24_ICAL_URLS", "")

# ── Reservas de prueba ficticias ─────────────────────────────────────────
# Números que siempre devuelven un estado concreto para poder probar la web
# sin depender de reservas reales ni del horario actual.
TEST_BOOKINGS = {
    "9999000001": {
        "estado":        "pre_checkin",
        "parte_submitted": False,
        "pin_available": False,
        "guest_name":    "Hermann Müller",
        "room_id":       "702398",
        "room_name":     "Playa del Albir",
        "arrival":       "2026-07-20",
        "departure":     "2026-07-22",
        "pin":           None,
        "rpv_link":      RPV_LINKS.get("702398"),
    },
    "9999000002": {
        "estado":        "pending_early",
        "parte_submitted": True,
        "pin_available": False,
        "guest_name":    "Hermann Müller",
        "room_id":       "702398",
        "room_name":     "Playa del Albir",
        "arrival":       "2026-07-20",
        "departure":     "2026-07-22",
        "pin":           None,
        "rpv_link":      None,
    },
    "9999000003": {
        "estado":        "staying",
        "parte_submitted": True,
        "pin_available": True,
        "guest_name":    "Hermann Müller",
        "room_id":       "702398",
        "room_name":     "Playa del Albir",
        "arrival":       "2026-07-20",
        "departure":     "2026-07-22",
        "pin":           ROOM_CONFIG.get("702398", {}).get("pin", "XXXXXX"),
        "rpv_link":      None,
    },
    "9999000011": {
        "estado":        "pre_checkin",
        "parte_submitted": False,
        "pin_available": False,
        "guest_name":    "Sophie Martin",
        "room_id":       "720841",
        "room_name":     "La Casa de la Primavera",
        "arrival":       "2026-07-20",
        "departure":     "2026-07-22",
        "pin":           None,
        "rpv_link":      RPV_LINKS.get("720841"),
    },
    "9999000012": {
        "estado":        "pending_early",
        "parte_submitted": True,
        "pin_available": False,
        "guest_name":    "Sophie Martin",
        "room_id":       "720841",
        "room_name":     "La Casa de la Primavera",
        "arrival":       "2026-07-20",
        "departure":     "2026-07-22",
        "pin":           None,
        "rpv_link":      None,
    },
    "9999000013": {
        "estado":        "staying",
        "parte_submitted": True,
        "pin_available": True,
        "guest_name":    "Sophie Martin",
        "room_id":       "720841",
        "room_name":     "La Casa de la Primavera",
        "arrival":       "2026-07-20",
        "departure":     "2026-07-22",
        "pin":           ROOM_CONFIG.get("720841", {}).get("pin", "XXXXXX"),
        "rpv_link":      None,
    },
}
