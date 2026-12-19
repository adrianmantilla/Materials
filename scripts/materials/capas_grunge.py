"""Biblioteca de grunge de la pestaña Capas: texturas en gris repetibles (CC0) para máscaras,
bordes con textura y variación de las capas.

Las texturas viven en ``grunge/`` junto a este módulo (las genera
``herramientas/generar_grunge.py``) y ``grunge/grunge.json`` guarda de cada una su nombre,
el tamaño recomendado en cm y los 101 percentiles de sus valores: con ellos la máscara
«Textura» usa «cantidad» como fracción de superficie sin hornear nada.

Sin Maya: se puede importar y probar fuera.
"""

import json
import os

CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "grunge")
_cache = {}


def catalogo():
    """Lista de texturas: [{"id", "nombre", "cm", "p"}...] (vacía si falta la carpeta)."""
    ruta = os.path.join(CARPETA, "grunge.json")
    try:
        marca = os.path.getmtime(ruta)
    except OSError:
        return []
    if _cache.get("marca") != marca:
        try:
            with open(ruta, encoding="utf-8") as f:
                datos = json.load(f)
            texturas = [t for t in datos.get("texturas", []) if t.get("id")]
        except (OSError, ValueError):
            texturas = []
        _cache.update(marca=marca, texturas=texturas, por_id={t["id"]: t for t in texturas})
    return list(_cache["texturas"])


def textura(clave):
    catalogo()
    return (_cache.get("por_id") or {}).get(clave)


def ids():
    return [t["id"] for t in catalogo()]


def existe(clave):
    return textura(clave) is not None


def nombre(clave):
    t = textura(clave)
    return t["nombre"] if t else clave


def cm(clave, defecto=30.0):
    t = textura(clave)
    return float(t.get("cm", defecto)) if t else defecto


def girar(clave):
    """¿Puede el triplanar girar la textura por celdas? No en las que tienen dirección
    (chorretones, roces, veta)."""
    t = textura(clave)
    return bool(t.get("girar", True)) if t else True


def percentiles(clave):
    t = textura(clave)
    p = (t or {}).get("p")
    return list(p) if isinstance(p, list) and len(p) == 101 else None


def ruta(clave):
    """Ruta absoluta del PNG (con / para que Maya la acepte igual en Windows)."""
    return os.path.join(CARPETA, clave + ".png").replace("\\", "/")


def mediana(clave):
    p = percentiles(clave)
    return p[50] if p else 0.5
