"""Materiales inteligentes de la pestaña Capas: pilas guardadas para reutilizar.

Un material inteligente es un JSON con la pila (sin calibraciones: dependen del objeto) y
una miniatura PNG con el mismo nombre al lado. Los incluidos viven en
``materials/inteligentes``; los del usuario, en ``<preferencias>/materials/capas_inteligentes``.
Como las máscaras se miden en fracción de superficie y los tamaños en cm reales, la misma
pila sirve para objetos distintos sin retocarla. No depende de Maya.
"""

import copy
import json
import os
import re
import unicodedata

from materials import capas as cp

FORMATO = 1
TIPO = "materials_capas_inteligente"
CARPETA_INCLUIDOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inteligentes")
SUBCARPETA_USUARIO = "capas_inteligentes"


def carpeta_usuario(carpeta_ajustes):
    return os.path.join(carpeta_ajustes, SUBCARPETA_USUARIO) if carpeta_ajustes else ""


def pila_limpia(pila):
    """Pila normalizada sin calibraciones ni capas ocultas borradas (se guardan tal cual)."""
    limpia = cp.normalizar(pila)
    for c in limpia["capas"]:
        if c.get("mascara"):
            c["mascara"].pop("calibracion", None)
    return limpia


def crear(pila, nombre, categoria="", descripcion=""):
    nombre = (nombre or "").strip()
    if not nombre:
        raise cp.ErrorPila("el material inteligente necesita un nombre")
    limpia = pila_limpia(pila)
    if not limpia["capas"]:
        raise cp.ErrorPila("la pila está vacía")
    return {"formato": FORMATO, "tipo": TIPO, "nombre": nombre, "categoria": (categoria or "").strip(),
            "descripcion": (descripcion or "").strip(), "pila": limpia}


def validar(datos):
    """Material inteligente normalizado (lanza ErrorPila si no lo es)."""
    if not isinstance(datos, dict) or datos.get("tipo") != TIPO:
        raise cp.ErrorPila("no es un material inteligente de Capas")
    if int(datos.get("formato", 0)) > FORMATO:
        raise cp.ErrorPila("material inteligente de una versión más nueva de Materials")
    return crear(datos.get("pila") or {}, datos.get("nombre"), datos.get("categoria", ""),
                 datos.get("descripcion", ""))


def aplicar(inteligente, pila=None, encima=False):
    """Pila nueva con el material inteligente: sustituye la pila o se añade encima."""
    nuevas = copy.deepcopy(validar(inteligente)["pila"]["capas"])
    if not encima or pila is None:
        return cp.normalizar({"formato": cp.FORMATO, "capas": nuevas})
    resultado = cp.normalizar(pila)
    # ids libres para las capas nuevas, y las máscaras «según otra capa» siguen a la suya
    cambio = {}
    for c in nuevas:
        nuevo = cp._nuevo_id(resultado)
        cambio[c.get("id")] = nuevo
        c["id"] = nuevo
        resultado["capas"].append(c)
    for c in nuevas:
        m = c.get("mascara")
        if m and m.get("generador") == "capa":
            m["capa"] = cambio.get(m.get("capa"), "")
    return cp.normalizar(resultado)


def nombre_archivo(nombre):
    """Nombre de archivo seguro (sin tildes ni espacios) para un material inteligente."""
    texto = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode("ascii")
    texto = re.sub(r"[^A-Za-z0-9]+", "_", texto).strip("_").lower()
    return texto or "material"


def ruta_miniatura(ruta_json):
    return os.path.splitext(ruta_json)[0] + ".png"


def cargar(ruta):
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError) as error:
        raise cp.ErrorPila("no se puede leer {}: {}".format(os.path.basename(ruta), error))
    return validar(datos)


def guardar(carpeta, inteligente, sobrescribir=False):
    """Guarda el material inteligente en ``carpeta`` y devuelve la ruta del JSON."""
    datos = validar(inteligente)
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, nombre_archivo(datos["nombre"]) + ".json")
    if os.path.exists(ruta) and not sobrescribir:
        raise cp.ErrorPila("ya existe un material inteligente con ese nombre")
    temporal = ruta + ".tmp"
    with open(temporal, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(temporal, ruta)
    return ruta


def borrar(ruta):
    for r in (ruta, ruta_miniatura(ruta)):
        try:
            os.remove(r)
        except OSError:
            pass


def listar(carpeta_ajustes="", incluidos=CARPETA_INCLUIDOS):
    """Lista de materiales inteligentes: los incluidos y luego los del usuario.

    Cada entrada: nombre, categoria, descripcion, ruta, miniatura (o None), propio, capas."""
    salida = []
    for carpeta, propio in ((incluidos, False), (carpeta_usuario(carpeta_ajustes), True)):
        if not carpeta or not os.path.isdir(carpeta):
            continue
        entradas = []
        for archivo in sorted(os.listdir(carpeta)):
            if not archivo.endswith(".json"):
                continue
            ruta = os.path.join(carpeta, archivo)
            try:
                datos = cargar(ruta)
            except cp.ErrorPila:
                continue
            miniatura = ruta_miniatura(ruta)
            entradas.append({"nombre": datos["nombre"], "categoria": datos["categoria"],
                             "descripcion": datos["descripcion"], "ruta": ruta,
                             "miniatura": miniatura if os.path.exists(miniatura) else None,
                             "propio": propio, "capas": len(datos["pila"]["capas"])})
        entradas.sort(key=lambda e: (e["categoria"].lower(), e["nombre"].lower()))
        salida.extend(entradas)
    return salida
