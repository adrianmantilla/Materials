"""Pila de capas de un objeto (pestaña Capas): el modelo, sin Maya.

La pila es la única verdad: se guarda como JSON en el objeto y los nodos de Arnold se
regeneran a partir de ella (``capas_maya``). Nada se enlaza a la biblioteca: al añadir
una capa se copian los valores de la receta.

Una pila::

    {"formato": 1,
     "capas": [  # de abajo arriba
        {"id": "c1", "nombre": "Acero", "visible": True, "opacidad": 1.0,
         "canales": ["color_base", "rugosidad", "metal"],
         "valores": {"color_base": "#8c8f94", "rugosidad": 0.35, "metal": 1.0},
         "mascara": None},
        {"id": "c2", "nombre": "Pintura", ...,
         "mascara": {"generador": "bordes", "radio": 2.5, "cantidad": 0.6, "dureza": 0.6,
                     "invertir": True, "ruido_borde": 0.0, "escala_ruido": 4.0,
                     "nivel": [0.0, 1.0], "contraste": 0.0}}]}

Canales con nombre fijo (regla 9 de la ruta): la exportación futura solo tendrá que
empaquetar estos canales, ya horneados.
"""

import copy
import json

from materials import color as col

FORMATO = 1

# canal -> (tipo, atributo de openPBRSurface, valor de fondo)
CANALES = {
    "color_base": ("rgb", "baseColor", "#808080"),
    "rugosidad": ("float", "specularRoughness", 0.5),
    "metal": ("float", "baseMetalness", 0.0),
}
ORDEN_CANALES = ("color_base", "rugosidad", "metal")

# Cuántas capas caben en un nodo aiLayerRgba / aiLayerFloat: 8 huecos, el primero es el
# fondo (o la salida del nodo anterior de la cadena).
HUECOS_NODO = 8
CAPAS_POR_NODO = HUECOS_NODO - 1

# Generadores de máscara y sus parámetros por defecto.
# - señal: lo que mide Arnold, llevada a 0..1 (1 = donde más hay de aquello).
# - cantidad: cuánta superficie cubre (0 nada, 1 todo).
# - dureza: 0 borde muy suave, 1 borde seco.
GENERADORES = {
    "bordes": {"radio": 2.5, "cantidad": 0.3, "dureza": 0.6},       # cantos convexos (aiCurvature)
    "huecos": {"radio": 6.0, "cantidad": 0.3, "dureza": 0.4},       # rincones (aiAmbientOcclusion)
    "direccion": {"eje": "+Y", "cantidad": 0.3, "dureza": 0.7},     # caras que miran a un eje
    "altura": {"desde": 0.0, "hasta": 20.0, "dureza": 0.5},         # cm en espacio del objeto, 1 abajo
    "ruido": {"escala": 10.0, "cantidad": 0.5, "dureza": 0.5},      # manchas (aiNoise), cm
}
EJES = ("+X", "-X", "+Y", "-Y", "+Z", "-Z")
FILTROS_DEFECTO = {"invertir": False, "ruido_borde": 0.0, "escala_ruido": 4.0, "nivel": [0.0, 1.0],
                   "contraste": 0.0}


class ErrorPila(ValueError):
    pass


def _acotar(v, a=0.0, b=1.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = a
    return min(b, max(a, v))


# ---------------------------------------------------------------- crear

def nueva_pila():
    return {"formato": FORMATO, "capas": []}


def _nuevo_id(pila):
    usados = {c.get("id") for c in pila.get("capas", [])}
    n = 1
    while "c{}".format(n) in usados:
        n += 1
    return "c{}".format(n)


def valores_de_receta(receta):
    """Los canales de una capa a partir de una receta de Materials (se copian, no se enlazan)."""
    return {"color_base": receta.get("color", CANALES["color_base"][2]),
            "rugosidad": _acotar(receta.get("rugosidad", 0.5)),
            "metal": _acotar(receta.get("metal", 0.0))}


def nueva_mascara(generador, **parametros):
    if generador not in GENERADORES:
        raise ErrorPila("generador desconocido: {}".format(generador))
    m = {"generador": generador}
    m.update(copy.deepcopy(GENERADORES[generador]))
    m.update(copy.deepcopy(FILTROS_DEFECTO))
    m.update(parametros)
    return normalizar_mascara(m)


def nueva_capa(pila, nombre, valores, mascara=None, canales=None, opacidad=1.0, receta=None):
    """Añade una capa encima de todas y la devuelve. ``valores``: canal -> valor."""
    capa = {"id": _nuevo_id(pila), "nombre": nombre, "visible": True, "opacidad": opacidad,
            "canales": list(canales) if canales else list(ORDEN_CANALES),
            "valores": dict(valores), "mascara": mascara}
    if receta:
        capa["receta"] = receta.get("nombre", "")
    capa = normalizar_capa(capa)
    pila.setdefault("capas", []).append(capa)
    return capa


# ---------------------------------------------------------------- normalizar

def normalizar_mascara(m):
    if not m:
        return None
    g = m.get("generador")
    if g not in GENERADORES:
        raise ErrorPila("generador desconocido: {}".format(g))
    salida = {"generador": g}
    for clave, defecto in list(GENERADORES[g].items()) + list(FILTROS_DEFECTO.items()):
        v = m.get(clave, defecto)
        if clave == "eje":
            v = v if v in EJES else "+Y"
        elif clave == "nivel":
            try:
                a, b = _acotar(v[0]), _acotar(v[1])
            except (TypeError, IndexError):
                a, b = 0.0, 1.0
            v = [min(a, b), max(a, b)] if a != b else [0.0, 1.0]
        elif clave == "invertir":
            v = bool(v)
        elif clave in ("radio", "escala", "escala_ruido"):
            v = _acotar(v, 0.01, 10000.0)
        elif clave in ("desde", "hasta"):
            v = _acotar(v, -100000.0, 100000.0)
        elif clave == "contraste":
            v = _acotar(v, -1.0, 1.0)
        else:
            v = _acotar(v)
        salida[clave] = v
    if g == "altura" and salida["desde"] == salida["hasta"]:
        salida["hasta"] = salida["desde"] + 1.0
    return salida


def normalizar_capa(capa):
    c = {"id": str(capa.get("id") or ""), "nombre": str(capa.get("nombre") or "Capa"),
         "visible": bool(capa.get("visible", True)), "opacidad": _acotar(capa.get("opacidad", 1.0))}
    canales = [k for k in ORDEN_CANALES if k in (capa.get("canales") or ORDEN_CANALES)]
    c["canales"] = canales
    valores = {}
    origen = capa.get("valores") or {}
    for canal in ORDEN_CANALES:
        tipo, _, fondo = CANALES[canal]
        v = origen.get(canal, fondo)
        if tipo == "rgb":
            v = v if col.hex_valido(v) else fondo
        else:
            v = _acotar(v)
        valores[canal] = v
    c["valores"] = valores
    c["mascara"] = normalizar_mascara(capa.get("mascara"))
    if capa.get("receta"):
        c["receta"] = str(capa["receta"])
    return c


def migrar(pila):
    """Lleva una pila guardada con un formato antiguo al actual (nunca falla por una pila vieja)."""
    if not isinstance(pila, dict):
        raise ErrorPila("la pila no es un diccionario")
    formato = pila.get("formato", 0)
    if formato > FORMATO:
        raise ErrorPila("pila de una versión más nueva de Materials (formato {})".format(formato))
    pila = copy.deepcopy(pila)
    if formato == 0:
        # formato 0 (prototipos de la fase 0): lista «capas» con «color», «rugosidad», «metal» sueltos
        for capa in pila.get("capas", []):
            if "valores" not in capa:
                capa["valores"] = {"color_base": capa.pop("color", None) or CANALES["color_base"][2],
                                   "rugosidad": capa.pop("rugosidad", 0.5), "metal": capa.pop("metal", 0.0)}
    pila["formato"] = FORMATO
    return pila


def normalizar(pila):
    pila = migrar(pila)
    capas, usados = [], set()
    for capa in pila.get("capas", []):
        c = normalizar_capa(capa)
        if not c["id"] or c["id"] in usados:
            c["id"] = _nuevo_id({"capas": capas})
        usados.add(c["id"])
        capas.append(c)
    return {"formato": FORMATO, "capas": capas}


def a_json(pila):
    return json.dumps(normalizar(pila), ensure_ascii=False, sort_keys=True)


def desde_json(texto):
    if not texto:
        return nueva_pila()
    try:
        datos = json.loads(texto)
    except ValueError as error:
        raise ErrorPila("JSON de la pila no válido: {}".format(error))
    return normalizar(datos)


# ---------------------------------------------------------------- editar

def capa(pila, capa_id):
    for c in pila["capas"]:
        if c["id"] == capa_id:
            return c
    raise ErrorPila("no hay capa {}".format(capa_id))


def mover(pila, capa_id, posicion):
    """Pone la capa en ``posicion`` (0 = abajo del todo)."""
    c = capa(pila, capa_id)
    pila["capas"].remove(c)
    posicion = max(0, min(len(pila["capas"]), int(posicion)))
    pila["capas"].insert(posicion, c)


def quitar(pila, capa_id):
    pila["capas"].remove(capa(pila, capa_id))


# ---------------------------------------------------------------- planos para el compilador

def plan_canal(pila, canal):
    """Capas que afectan a un canal, de abajo arriba: lista de (capa, valor). Sin las ocultas."""
    if canal not in CANALES:
        raise ErrorPila("canal desconocido: {}".format(canal))
    return [(c, c["valores"][canal]) for c in pila["capas"] if c["visible"] and canal in c["canales"]]


def valor_lineal(canal, valor):
    """Valor tal como se escribe en el nodo: color lineal (tupla) o float."""
    if CANALES[canal][0] == "rgb":
        return tuple(col.hex_a_lineal(valor))
    return float(valor)


def encadenar(n_capas):
    """Reparto de capas en nodos de 8 huecos: lista de listas de índices de capa.

    El hueco 1 de cada nodo es el fondo (primer nodo) o la salida del nodo anterior,
    así que caben 7 capas por nodo. Con 0 capas hay un nodo solo con el fondo."""
    if n_capas <= 0:
        return [[]]
    return [list(range(i, min(i + CAPAS_POR_NODO, n_capas))) for i in range(0, n_capas, CAPAS_POR_NODO)]


def umbrales(cantidad, dureza):
    """(entrada_min, entrada_max) del aiRange que convierte la señal 0..1 en máscara.

    La máscara vale 0 por debajo de ``entrada_min`` y 1 por encima de ``entrada_max``.
    Con cantidad 0 no cubre nada y con cantidad 1 lo cubre todo; la dureza estrecha la
    rampa (1 = borde casi seco)."""
    cantidad, dureza = _acotar(cantidad), _acotar(dureza)
    ancho = 0.02 + 0.6 * (1.0 - dureza)
    centro = (1.0 - cantidad) * (1.0 + ancho) - ancho / 2.0
    return centro - ancho / 2.0, centro + ancho / 2.0
