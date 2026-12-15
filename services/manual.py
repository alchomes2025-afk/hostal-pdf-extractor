"""
services/manual.py — El manual de la app que sirve la propia app (`GET /mobile/manual`), filtrado por el perfil de la sesión.

El texto vive versionado en `docs/manual_app.md`, con bloques `<!--si: permiso1|permiso2-->` … `<!--/si-->` que solo ve quien tenga alguno de esos permisos
(services/accesos.py). A eso se le añade una lista de rutas GENERADA desde `rutas_permisos.py` y el mapa de URL real de Flask, así que nunca se queda desfasada.
El manual NO lleva PIN, claves ni datos de huéspedes (un test lo comprueba). Cada vez que cambie una ruta o una pantalla, hay que actualizar docs/manual_app.md en el mismo commit.
"""
import os
import re
import subprocess

RUTA_MANUAL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "manual_app.md")
_BLOQUE = re.compile(r"<!--si:\s*([^>]*?)\s*-->\n?(.*?)<!--/si-->\n?", re.DOTALL)
_FECHA = re.compile(r"<!--\s*manual:\s*(\d{4}-\d{2}-\d{2})\s*-->")


def leer():
    with open(RUTA_MANUAL, encoding="utf-8") as f:
        return f.read()


def fecha_manual(texto=None):
    m = _FECHA.search(texto if texto is not None else leer())
    return m.group(1) if m else ""


def filtrar(texto, perfil):
    """Quita los bloques para los que el perfil no tiene ningún permiso, y las marcas de los que sí tiene."""
    def _sustituir(m):
        permisos = [p.strip() for p in m.group(1).split("|") if p.strip()]
        return m.group(2) if perfil and any(perfil.tiene(p) for p in permisos) else ""
    salida = _BLOQUE.sub(_sustituir, texto)
    salida = _FECHA.sub("", salida)
    return re.sub(r"\n{3,}", "\n\n", salida).strip() + "\n"


def commit():
    """El commit del backend en marcha: lo pone Render al desplegar; en local, el del repositorio."""
    valor = (os.environ.get("RENDER_GIT_COMMIT") or "").strip()
    if valor:
        return valor[:7]
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=os.path.dirname(RUTA_MANUAL), capture_output=True, text=True, timeout=3).stdout.strip() or "desconocido"
    except Exception:
        return "desconocido"


def rutas_del_perfil(perfil, url_map):
    """Las rutas de la app que este perfil puede usar (por los permisos de rutas_permisos.py), con sus métodos: [{ruta, metodos}], ordenadas."""
    from rutas_permisos import PERMISOS_RUTAS
    visto = {}
    for regla in url_map.iter_rules():
        permisos = PERMISOS_RUTAS.get(regla.endpoint)
        if permisos and any(perfil.tiene(p) for p in permisos):
            visto.setdefault(regla.rule, set()).update(regla.methods - {"HEAD", "OPTIONS"})
    return [{"ruta": r, "metodos": sorted(m)} for r, m in sorted(visto.items())]


def manual_para(perfil, url_map):
    texto = leer()
    rutas = rutas_del_perfil(perfil, url_map)
    return {"perfil": perfil.id, "perfil_nombre": perfil.nombre, "fecha_manual": fecha_manual(texto), "commit": commit(), "manual": filtrar(texto, perfil), "rutas": rutas}
