"""
mobile_manual.py — El manual de la app, servido por la propia app y filtrado por el perfil de la sesión.

  GET /mobile/manual   (manual.ver, todos los perfiles) → {perfil, fecha_manual, commit, manual (texto), rutas: [{ruta, metodos}]}

Solo lectura. Pensado para que el asistente de cada persona (p. ej. el Claude de Ione) lo pida al empezar cada sesión y sepa cómo está la app. Ver services/manual.py.
"""
from flask import Blueprint, current_app, jsonify

from mobile_routes import exigir_permiso, perfil_actual
from services import manual

manual_bp = Blueprint("manual", __name__, url_prefix="/mobile/manual")
manual_bp.before_request(exigir_permiso)


@manual_bp.route("", methods=["GET"])
def manual_ver():
    return jsonify({"ok": True, **manual.manual_para(perfil_actual(), current_app.url_map)})
