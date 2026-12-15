"""
mobile_buzon.py — Buzón de sugerencias e incidencias de la App de Gestión (lo ven todos los perfiles; lo gestiona el propietario).

  POST /mobile/buzon          (buzon.enviar)    {tipo: fallo|mejora|duda, texto, pantalla?} → deja una entrada. El perfil y el nombre los pone el servidor.
  GET  /mobile/buzon          (buzon.enviar)    ?estado=&todas=1 → las entradas de quien pregunta; con `todas=1` y permiso de gestión (propietario), las de todos, con autor
  POST /mobile/buzon/estado   (buzon.gestionar) {id, estado?, respuesta?} → cambia el estado y/o responde

Lógica y topes en services/buzon.py; el permiso de cada ruta, en rutas_permisos.py.
"""
import logging

from flask import Blueprint, jsonify, request

from mobile_routes import auditar_actividad, exigir_permiso, nombre_actual, perfil_actual, tiene_permiso
from services import accesos
from services import buzon

logger = logging.getLogger(__name__)
buzon_bp = Blueprint("buzon", __name__, url_prefix="/mobile/buzon")
buzon_bp.before_request(exigir_permiso)
buzon_bp.after_request(auditar_actividad)


def _error(e):
    return jsonify({"ok": False, "error": str(e)}), getattr(e, "status", 400)


@buzon_bp.route("", methods=["POST"])
def buzon_crear():
    datos = request.get_json(silent=True) or {}
    try:
        doc_id = buzon.crear(perfil_actual(), nombre_actual(), datos)
    except buzon.ErrorBuzon as e:
        return _error(e)
    return jsonify({"ok": True, "id": doc_id})


@buzon_bp.route("", methods=["GET"])
def buzon_listar():
    todas = request.args.get("todas") in ("1", "true") and tiene_permiso(accesos.BUZON_GESTIONAR)
    estado = request.args.get("estado") if request.args.get("estado") in buzon.ESTADOS else None
    try:
        entradas = buzon.listar(perfil_actual(), nombre_actual(), todas=todas, estado=estado)
    except buzon.ErrorBuzon as e:
        return _error(e)
    return jsonify({"ok": True, "entradas": entradas, "todas": todas, "puede_gestionar": tiene_permiso(accesos.BUZON_GESTIONAR),
                    "tipos": buzon.TIPOS, "estados": list(buzon.ESTADOS)})


@buzon_bp.route("/estado", methods=["POST"])
def buzon_estado():
    datos = request.get_json(silent=True) or {}
    try:
        entrada = buzon.actualizar(datos.get("id"), datos, nombre_actual() or perfil_actual().nombre)
    except buzon.ErrorBuzon as e:
        return _error(e)
    logger.info(f"[buzon] Entrada {entrada['id']} → {entrada['estado']} por {nombre_actual() or perfil_actual().id}")
    return jsonify({"ok": True, "entrada": entrada})


@buzon_bp.route("/novedades", methods=["GET"])
def buzon_novedades():
    solo = request.args.get("no_leidas") in ("1", "true")
    try:
        filas = buzon.listar_novedades(perfil_actual(), nombre_actual(), solo_no_leidas=solo)
        sin_leer = len(filas) if solo else len([f for f in filas if not f["leida"]])
    except buzon.ErrorBuzon as e:
        return _error(e)
    return jsonify({"ok": True, "novedades": filas, "sin_leer": sin_leer, "tipos": buzon.TIPOS_NOVEDAD})


@buzon_bp.route("/novedades", methods=["POST"])
def buzon_novedad_publicar():
    datos = request.get_json(silent=True) or {}
    try:
        doc_id = buzon.publicar_novedad(datos, nombre_actual() or perfil_actual().nombre)
    except buzon.ErrorBuzon as e:
        return _error(e)
    return jsonify({"ok": True, "id": doc_id})


@buzon_bp.route("/novedades/leer", methods=["POST"])
def buzon_novedades_leer():
    datos = request.get_json(silent=True) or {}
    ids = datos.get("ids")
    if ids is not None and not (isinstance(ids, list) and all(isinstance(i, str) for i in ids)):
        return jsonify({"ok": False, "error": "ids no válidos"}), 400
    try:
        n = buzon.marcar_leidas(perfil_actual(), nombre_actual(), ids)
    except buzon.ErrorBuzon as e:
        return _error(e)
    return jsonify({"ok": True, "marcadas": n})
